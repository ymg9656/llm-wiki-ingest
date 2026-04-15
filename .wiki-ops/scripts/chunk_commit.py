#!/usr/bin/env python3
"""Helper invoked from the /ingest-chunk slash command to atomically
update a chunk's status in manifest.json.

Usage:
  python chunk_commit.py mark-ingested <chunk_id> \
      --raw-sessions path1[,path2,...] \
      [--notes-touched path1[,path2,...]]

  python chunk_commit.py mark-failed <chunk_id> --error "..."

Splits manifest mutation from the LLM content work so the slash command
only needs one deterministic call per chunk.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from common import expand, find_wiki_root, load_config, now_iso  # noqa: E402
import manifest as mf  # noqa: E402


def _split(s: str | None) -> list[str]:
    if not s:
        return []
    return [x.strip() for x in s.split(",") if x.strip()]


def _load_wiki():
    root = find_wiki_root(Path.cwd())
    cfg = load_config(root / ".wiki-ops" / "config.yaml")
    manifest_path = root / cfg.get("manifest_file", ".wiki-ops/manifest.json")
    return root, cfg, manifest_path


def cmd_mark_ingested(args: argparse.Namespace) -> int:
    root, _cfg, manifest_path = _load_wiki()
    raw_sessions = _split(args.raw_sessions)
    notes_touched = _split(args.notes_touched)

    if not raw_sessions:
        print("error: --raw-sessions required", file=sys.stderr)
        return 2

    with mf.lock(manifest_path):
        m = mf.load(manifest_path)
        if m is None:
            print("error: manifest not found", file=sys.stderr)
            return 3
        chunk = mf.find_chunk(m, args.chunk_id)
        if chunk is None:
            print(f"error: chunk not found: {args.chunk_id}", file=sys.stderr)
            return 4
        if chunk["status"] == "ingested":
            print(f"already ingested: {args.chunk_id} (idempotent skip)")
            return 0
        if chunk["status"] not in ("staged",):
            print(
                f"error: chunk not in staged state: {args.chunk_id} "
                f"(status={chunk['status']})",
                file=sys.stderr,
            )
            return 5

        chunk["status"] = "ingested"
        chunk["ingested_at"] = now_iso()
        chunk["raw_sessions_created"] = raw_sessions
        chunk["notes_touched"] = notes_touched
        chunk["error"] = None
        mf.save(manifest_path, m)

    print(f"marked ingested: {args.chunk_id}")
    return 0


def cmd_mark_failed(args: argparse.Namespace) -> int:
    root, _cfg, manifest_path = _load_wiki()
    with mf.lock(manifest_path):
        m = mf.load(manifest_path)
        chunk = mf.find_chunk(m, args.chunk_id)
        if chunk is None:
            print(f"error: chunk not found: {args.chunk_id}", file=sys.stderr)
            return 4
        chunk["status"] = "failed"
        chunk["error"] = args.error
        chunk["retry_count"] = chunk.get("retry_count", 0) + 1
        mf.save(manifest_path, m)
    print(f"marked failed: {args.chunk_id}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_ing = sub.add_parser("mark-ingested")
    p_ing.add_argument("chunk_id")
    p_ing.add_argument("--raw-sessions", required=True,
                       help="comma-separated raw/sessions paths")
    p_ing.add_argument("--notes-touched", default="",
                       help="comma-separated notes paths")
    p_ing.set_defaults(func=cmd_mark_ingested)

    p_fail = sub.add_parser("mark-failed")
    p_fail.add_argument("chunk_id")
    p_fail.add_argument("--error", required=True)
    p_fail.set_defaults(func=cmd_mark_failed)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
