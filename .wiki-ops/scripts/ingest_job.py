#!/usr/bin/env python3
"""IngestJob — Spring Batch style orchestrator.

Main loop:
  while (item = reader.read()):
      processed = processor.process(item)
      chunk = aggregator.add(processed)
      if chunk: writer.commit(chunk)
  chunk = aggregator.flush()
  if chunk: writer.commit(chunk)

Fail-fast: any commit failure aborts the job, marking the run aborted.
No per-run limit: runs until reader is exhausted or external timeout
(the scheduled task frames the wall-clock budget).

Usage:
  python ingest_job.py            # normal run
  python ingest_job.py --dry-run  # plan + pack only, no stage/LLM/manifest mutation
  python ingest_job.py --limit N  # stop after N successfully committed chunks
  python ingest_job.py --verbose
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from aggregator import ChunkAggregator  # noqa: E402
from common import expand, find_wiki_root, load_config, now_compact  # noqa: E402
import manifest as mf  # noqa: E402
from processor import EventProcessor  # noqa: E402
from reader import SessionReader  # noqa: E402
from writer import ChunkCommitError, ChunkWriter  # noqa: E402


def _setup_logging(log_dir: Path, verbose: bool) -> logging.Logger:
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / f"ingest-{now_compact()[:8]}.log"
    level = logging.DEBUG if verbose else logging.INFO
    fmt = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    logging.basicConfig(
        level=level,
        format=fmt,
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler(log_file, encoding="utf-8"),
        ],
    )
    return logging.getLogger("ingest_job")


def _ensure_manifest(manifest_path: Path, config: dict) -> None:
    if manifest_path.exists():
        return
    snapshot = {
        "target_lines_per_chunk": config.get("target_lines_per_chunk", 1000),
        "max_chunk_tolerance": config.get("max_chunk_tolerance", 1.2),
        "claude_roots": config.get("claude_roots", []),
    }
    m = mf.empty_manifest(snapshot)
    with mf.lock(manifest_path):
        mf.save(manifest_path, m)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true",
                    help="Plan + pack only, no stage/LLM/manifest writes.")
    ap.add_argument("--limit", type=int, default=0,
                    help="Stop after N successfully committed chunks (0 = unlimited).")
    ap.add_argument("--verbose", "-v", action="store_true")
    ap.add_argument("--config", default=None)
    ap.add_argument("--claude-bin", default="claude")
    args = ap.parse_args()

    wiki_root = find_wiki_root(Path.cwd())
    config_path = Path(args.config) if args.config else wiki_root / ".wiki-ops" / "config.yaml"
    config = load_config(config_path)
    manifest_path = wiki_root / config.get("manifest_file", ".wiki-ops/manifest.json")
    stage_dir = wiki_root / config.get("stage_dir", ".wiki-ops/stage")
    log_dir = wiki_root / config.get("log_dir", ".wiki-ops/logs")

    logger = _setup_logging(log_dir, args.verbose)
    logger.info("ingest job start — wiki_root=%s dry_run=%s limit=%s",
                wiki_root, args.dry_run, args.limit or "∞")

    _ensure_manifest(manifest_path, config)
    with mf.lock(manifest_path):
        m = mf.load(manifest_path)

    # Warn if stale staged chunks remain from a prior interrupted run
    stale = [c for c in m["chunks"] if c["status"] == "staged"]
    if stale:
        logger.warning(
            "found %d stale 'staged' chunk(s) from a prior interrupted run: %s",
            len(stale), ", ".join(c["id"] for c in stale),
        )
        logger.warning(
            "run `python3 .wiki-ops/scripts/cleanup_stale.py --apply` before this job "
            "to avoid duplicate raw/sessions files"
        )
        if not args.dry_run:
            return 3

    try:
        reader = SessionReader(config, m)
    except RuntimeError as e:
        logger.error("reader init failed: %s", e)
        return 2

    plan = reader.plan()
    logger.info("plan: %d SessionItems, %d new lines",
                len(plan), sum(it.line_count for it in plan))
    if args.verbose or args.dry_run:
        for it in plan[:50]:
            logger.info("  %s  %s[%d..%d) lines=%d",
                        it.project, it.session_id, it.start_line, it.end_line, it.line_count)
        if len(plan) > 50:
            logger.info("  … and %d more items", len(plan) - 50)

    if not plan:
        logger.info("no pending work — job exits clean")
        return 0

    processor = EventProcessor(config.get("secret_patterns") or [])
    aggregator = ChunkAggregator(
        target_lines=config.get("target_lines_per_chunk", 1000),
        tolerance=config.get("max_chunk_tolerance", 1.2),
    )
    writer = ChunkWriter(
        wiki_root=wiki_root,
        manifest_path=manifest_path,
        stage_dir=stage_dir,
        subprocess_timeout=config.get("ingest_chunk_timeout_seconds", 1200),
        pacing_seconds=config.get("ingest_chunk_pacing_seconds", 2),
        claude_bin=args.claude_bin,
        dry_run=args.dry_run,
    )

    # Start run record
    run_id = f"run-{now_compact()}"
    if not args.dry_run:
        with mf.lock(manifest_path):
            m = mf.load(manifest_path)
            mf.start_run(m, run_id)
            mf.save(manifest_path, m)
        logger.info("run started: %s", run_id)

    processed_chunks = 0
    failed_chunks = 0
    reason = "reader-exhausted"
    status = "completed"

    def _commit_if_any(ch) -> bool:
        nonlocal processed_chunks
        if ch is None:
            return True
        try:
            writer.commit(ch)
        except ChunkCommitError as e:
            logger.error("chunk commit failed: %s", e)
            return False
        processed_chunks += 1
        logger.info("committed chunk #%d  project=%s lines=%d sources=%d",
                    processed_chunks, ch.project, ch.total_lines, ch.source_count)
        return True

    try:
        for item in reader:
            processed = processor.process(item)
            chunk = aggregator.add(processed)
            if chunk is not None:
                if not _commit_if_any(chunk):
                    failed_chunks += 1
                    status = "aborted"
                    reason = "fail-fast"
                    break
                if args.limit and processed_chunks >= args.limit:
                    status = "completed"
                    reason = "limit-reached"
                    break

        if status == "completed" and reason != "limit-reached":
            tail = aggregator.flush()
            if tail is not None:
                if not _commit_if_any(tail):
                    failed_chunks += 1
                    status = "aborted"
                    reason = "fail-fast"

    except KeyboardInterrupt:
        logger.warning("keyboard interrupt")
        status = "aborted"
        reason = "interrupt"
    except Exception as e:
        logger.exception("unexpected error: %s", e)
        status = "aborted"
        reason = f"error: {e}"

    if not args.dry_run:
        with mf.lock(manifest_path):
            m = mf.load(manifest_path)
            mf.end_run(m, run_id, status=status, reason=reason)
            # Update run counters on the run we just ended
            for r in m["runs"]:
                if r["run_id"] == run_id:
                    r["processed_chunks"] = processed_chunks
                    r["failed_chunks"] = failed_chunks
                    break
            mf.save(manifest_path, m)

    logger.info("run end: id=%s status=%s reason=%s processed=%d failed=%d",
                run_id, status, reason, processed_chunks, failed_chunks)

    return 0 if status == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
