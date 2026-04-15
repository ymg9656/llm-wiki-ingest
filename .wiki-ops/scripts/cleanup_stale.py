#!/usr/bin/env python3
"""Clean up staged chunks left over from an interrupted prior run.

A chunk remains in `staged` state when:
  - ingest_job.py wrote the stage file and appended to manifest
  - but the /ingest-chunk subprocess failed or was killed before calling
    chunk_commit.py mark-ingested.

Partial side effects may include:
  - stage file on disk (pre-subprocess)
  - raw/sessions/<chunk-id>-*.md (if subprocess got past the `mv`)
  - notes/sources/<chunk-id>-*.md (if subprocess got past sources synthesis)
  - modifications to existing notes/entities/concepts/decisions/anti-patterns
    (cannot be reverted — must be re-reviewed by next run)

This script:
  1. Finds staged chunks in manifest
  2. Deletes their stage file (if present)
  3. Deletes their dedicated chunk-id-scoped outputs (raw/sessions,
     notes/sources only — never touches shared notes pages)
  4. Marks the chunk as `failed` with retry_count incremented
  5. Cursor remains at the pre-chunk position, so next run re-processes

Usage:
  python cleanup_stale.py            # dry-run, report only
  python cleanup_stale.py --apply    # actually delete
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from common import find_wiki_root, load_config  # noqa: E402
import manifest as mf  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true",
                    help="Actually delete files and update manifest. Default is dry-run.")
    args = ap.parse_args()

    wiki_root = find_wiki_root(Path.cwd())
    cfg = load_config(wiki_root / ".wiki-ops" / "config.yaml")
    manifest_path = wiki_root / cfg.get("manifest_file", ".wiki-ops/manifest.json")

    with mf.lock(manifest_path):
        m = mf.load(manifest_path)
        if m is None:
            print("no manifest — nothing to clean")
            return 0

        stale = [c for c in m["chunks"] if c["status"] == "staged"]
        if not stale:
            print("no staged chunks — clean")
            return 0

        print(f"found {len(stale)} staged chunk(s) to clean:")
        cleaned = 0
        for chunk in stale:
            cid = chunk["id"]
            project = chunk["project"]
            to_delete: list[Path] = []

            # Stage file
            sf = chunk.get("stage_file")
            if sf:
                p = wiki_root / sf
                if p.exists():
                    to_delete.append(p)

            # raw/sessions dedicated file (1:1 with chunk)
            raw_candidates = list(
                (wiki_root / "raw" / "sessions").glob(f"{cid}-*.md")
            )
            to_delete.extend(raw_candidates)

            # notes/sources dedicated file (1:1 with chunk)
            notes_candidates = list(
                (wiki_root / "notes" / "sources").glob(f"{cid}-*.md")
            )
            to_delete.extend(notes_candidates)

            print(f"  {cid} ({project}):")
            for p in to_delete:
                print(f"    - {p.relative_to(wiki_root)}")
            if not to_delete:
                print("    - (no files to remove)")
            print(f"    → mark failed, retry_count {chunk.get('retry_count', 0)} → "
                  f"{chunk.get('retry_count', 0) + 1}")

            if args.apply:
                for p in to_delete:
                    p.unlink()
                chunk["status"] = "failed"
                chunk["error"] = (
                    (chunk.get("error") or "")
                    + " [cleaned by cleanup_stale.py]"
                ).strip()
                chunk["retry_count"] = chunk.get("retry_count", 0) + 1
                cleaned += 1

        if args.apply:
            mf.save(manifest_path, m)
            print(f"\ncleaned {cleaned} stale chunk(s). next ingest_job run will reprocess them.")
        else:
            print(f"\ndry-run only. re-run with --apply to actually delete.")
            print("NOTE: shared notes pages (entities/concepts/decisions/anti-patterns) are")
            print("NOT touched — next run's LLM will re-visit and extend them as needed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
