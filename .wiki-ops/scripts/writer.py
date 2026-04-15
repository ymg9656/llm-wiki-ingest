"""ChunkWriter — commits one Chunk atomically.

Pipeline per chunk:
  1. Generate chunk_id (monotonic, timestamped).
  2. Build stage markdown and write to stage_dir.
  3. Append chunk to manifest with status=staged, save atomically.
  4. Spawn `claude -p "/ingest-chunk --chunk-id <id>"` (subprocess).
     The slash command performs the LLM content work and calls
     `chunk_commit.py mark-ingested` to flip the chunk status.
  5. Re-load manifest and verify chunk.status == "ingested".
  6. Advance cursors for all sources of this chunk.
  7. Save manifest.

Fail-fast: any failure raises, caller (IngestJob) aborts.
"""
from __future__ import annotations

import itertools
import logging
import subprocess
import time
from pathlib import Path
from typing import Iterable

import manifest as mf
from aggregator import Chunk
from common import now_compact, now_iso

log = logging.getLogger(__name__)


class ChunkCommitError(RuntimeError):
    pass


class ChunkWriter:
    def __init__(
        self,
        *,
        wiki_root: Path,
        manifest_path: Path,
        stage_dir: Path,
        subprocess_timeout: int = 1200,
        pacing_seconds: float = 2.0,
        claude_bin: str = "claude",
        dry_run: bool = False,
    ):
        self.wiki_root = wiki_root
        self.manifest_path = manifest_path
        self.stage_dir = stage_dir
        self.subprocess_timeout = subprocess_timeout
        self.pacing_seconds = pacing_seconds
        self.claude_bin = claude_bin
        self.dry_run = dry_run
        self._seq = itertools.count(1)
        self._prefix = now_compact()

    def _new_chunk_id(self) -> str:
        return f"chunk-{self._prefix}-{next(self._seq):04d}"

    def _build_stage_markdown(self, chunk: Chunk, chunk_id: str) -> str:
        sources_yaml = "\n".join(
            f"  - path: {it.source.path}\n"
            f"    line_range: [{it.source.start_line}, {it.source.end_line}]"
            for it in chunk.items
        )
        frontmatter = (
            "---\n"
            "type: ingest-chunk\n"
            f"chunk_id: {chunk_id}\n"
            f"project: {chunk.project}\n"
            f"total_lines: {chunk.total_lines}\n"
            f"event_count: {chunk.event_count}\n"
            f"source_count: {chunk.source_count}\n"
            "sources:\n"
            f"{sources_yaml}\n"
            "status: staged\n"
            "---\n\n"
            f"# {chunk.project} — {chunk_id}\n"
        )
        body = "".join(it.markdown for it in chunk.items)
        return frontmatter + body

    def _chunk_record(self, chunk: Chunk, chunk_id: str, stage_path: Path) -> dict:
        return {
            "id": chunk_id,
            "created_at": now_iso(),
            "project": chunk.project,
            "sources": [
                {
                    "path": str(it.source.path),
                    "line_range": [it.source.start_line, it.source.end_line],
                }
                for it in chunk.items
            ],
            "total_lines": chunk.total_lines,
            "event_count": chunk.event_count,
            "status": "staged",
            "stage_file": str(stage_path.relative_to(self.wiki_root)),
            "staged_at": now_iso(),
            "ingested_at": None,
            "raw_sessions_created": [],
            "notes_touched": [],
            "error": None,
            "retry_count": 0,
        }

    def commit(self, chunk: Chunk) -> dict:
        """Execute the full commit pipeline for one chunk.

        Returns the chunk record from the manifest (post-commit).
        Raises ChunkCommitError on any failure. Caller must abort.
        """
        chunk_id = self._new_chunk_id()
        stage_path = self.stage_dir / f"{chunk_id}-{chunk.project}.md"

        if self.dry_run:
            log.info(
                "[dry-run] would commit %s: project=%s lines=%d sources=%d",
                chunk_id, chunk.project, chunk.total_lines, chunk.source_count,
            )
            return {
                "id": chunk_id, "project": chunk.project,
                "total_lines": chunk.total_lines, "status": "dry-run",
            }

        # 1. Write stage file
        self.stage_dir.mkdir(parents=True, exist_ok=True)
        stage_md = self._build_stage_markdown(chunk, chunk_id)
        stage_path.write_text(stage_md)

        # 2. Append chunk to manifest (status=staged)
        with mf.lock(self.manifest_path):
            m = mf.load(self.manifest_path)
            if m is None:
                raise ChunkCommitError("manifest missing at stage step")
            record = self._chunk_record(chunk, chunk_id, stage_path)
            mf.append_chunk(m, record)
            # Ensure cursor entries exist for every source (so LLM step can see them)
            for it in chunk.items:
                src = it.source
                path_key = str(src.path)
                if path_key not in m["cursors"]:
                    mf.set_cursor(
                        m, path_key,
                        project=src.project,
                        line_count_seen=src.start_line,
                        mtime_seen=src.mtime,
                        sha256_at_seen=src.sha256,
                        first_ts=src.first_ts,
                        last_chunk_id=None,
                    )
            mf.save(self.manifest_path, m)

        # 3. Invoke /ingest-chunk via claude -p
        self._run_claude_ingest(chunk_id)

        # 4. Verify chunk is ingested
        with mf.lock(self.manifest_path):
            m = mf.load(self.manifest_path)
            rec = mf.find_chunk(m, chunk_id)
            if rec is None:
                raise ChunkCommitError(f"chunk disappeared: {chunk_id}")
            if rec["status"] != "ingested":
                raise ChunkCommitError(
                    f"chunk not ingested: id={chunk_id} status={rec['status']} "
                    f"error={rec.get('error')}"
                )
            for rs in rec.get("raw_sessions_created", []):
                rs_path = self.wiki_root / rs if not Path(rs).is_absolute() else Path(rs)
                if not rs_path.exists():
                    raise ChunkCommitError(
                        f"raw/sessions file missing: {rs} (chunk {chunk_id})"
                    )

            # 5. Advance cursors
            for it in chunk.items:
                mf.advance_cursor(
                    m, str(it.source.path),
                    new_line_count=it.source.end_line,
                    chunk_id=chunk_id,
                )
            mf.save(self.manifest_path, m)

        time.sleep(self.pacing_seconds)
        return rec

    def _run_claude_ingest(self, chunk_id: str) -> None:
        cmd = [self.claude_bin, "-p", "--model", "sonnet", f"/ingest-chunk {chunk_id}"]
        log.info("invoking claude: %s (cwd=%s, timeout=%ds)",
                 " ".join(cmd), self.wiki_root, self.subprocess_timeout)
        for attempt in (1, 2):
            try:
                result = subprocess.run(
                    cmd,
                    cwd=str(self.wiki_root),
                    timeout=self.subprocess_timeout,
                    check=False,
                    capture_output=True,
                    text=True,
                )
            except subprocess.TimeoutExpired as e:
                raise ChunkCommitError(
                    f"claude subprocess timeout: chunk={chunk_id} after {self.subprocess_timeout}s"
                ) from e
            except FileNotFoundError as e:
                raise ChunkCommitError(
                    f"claude binary not found: {self.claude_bin}"
                ) from e
            if result.returncode == 0:
                return
            err_msg = (
                f"claude subprocess failed: chunk={chunk_id} "
                f"rc={result.returncode} attempt={attempt}/2\n"
                f"stdout(tail):\n{(result.stdout or '')[-1000:]}\n"
                f"stderr:\n{result.stderr or ''}"
            )
            if attempt == 1:
                log.warning("%s — retrying in 5s", err_msg)
                time.sleep(5)
                continue
            raise ChunkCommitError(err_msg)
