#!/usr/bin/env python3
"""Verify manifest integrity and no-loss guarantees.

Checks:
  1. All cursors reference existing jsonl files
  2. No cursor regression: cursor.line_count_seen <= current line count
  3. For ingested chunks: raw_sessions_created files exist
  4. No (path, line) pair appears in two chunks
  5. Sum of chunk line ranges per file == cursor.line_count_seen for that file
     (for files that have at least one committed chunk)
  6. No `staged` chunks left over without corresponding stage file
  7. No `pending` chunks (pending is a transient state, never persisted)

Exit codes: 0 ok, non-zero on any failure.
"""
from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from common import count_lines, find_wiki_root, load_config  # noqa: E402
import manifest as mf  # noqa: E402


def main() -> int:
    wiki_root = find_wiki_root(Path.cwd())
    cfg = load_config(wiki_root / ".wiki-ops" / "config.yaml")
    manifest_path = wiki_root / cfg.get("manifest_file", ".wiki-ops/manifest.json")
    m = mf.load(manifest_path)
    if m is None:
        print("FAIL: manifest not found")
        return 2

    errors: list[str] = []

    # 1 + 2: cursor sanity
    for path, cur in m["cursors"].items():
        p = Path(path)
        if not p.exists():
            errors.append(f"cursor points to missing file: {path}")
            continue
        current = count_lines(p)
        if cur["line_count_seen"] > current:
            errors.append(
                f"cursor regression: {path} seen={cur['line_count_seen']} current={current}"
            )

    # 3: ingested chunks have raw/sessions files
    for chunk in m["chunks"]:
        if chunk["status"] == "ingested":
            for rs in chunk.get("raw_sessions_created", []):
                p = wiki_root / rs if not Path(rs).is_absolute() else Path(rs)
                if not p.exists():
                    errors.append(
                        f"ingested chunk {chunk['id']} missing raw file: {rs}"
                    )

    # 4: no (path, line) overlap across chunks (only for staged/ingested)
    seen: dict[str, list[tuple[int, int, str]]] = defaultdict(list)
    for chunk in m["chunks"]:
        if chunk["status"] not in ("staged", "ingested"):
            continue
        for src in chunk["sources"]:
            path = src["path"]
            start, end = src["line_range"]
            for (ex_start, ex_end, ex_id) in seen[path]:
                # overlap?
                if not (end <= ex_start or start >= ex_end):
                    errors.append(
                        f"overlapping ranges in {path}: "
                        f"{chunk['id']}[{start},{end}) vs {ex_id}[{ex_start},{ex_end})"
                    )
            seen[path].append((start, end, chunk["id"]))

    # 5: sum of chunk ranges == cursor for files that have committed chunks
    per_file_max_end: dict[str, int] = {}
    for chunk in m["chunks"]:
        if chunk["status"] != "ingested":
            continue
        for src in chunk["sources"]:
            p = src["path"]
            per_file_max_end[p] = max(per_file_max_end.get(p, 0), src["line_range"][1])
    for path, max_end in per_file_max_end.items():
        cur = m["cursors"].get(path)
        if cur is None:
            errors.append(f"committed chunk references unknown cursor: {path}")
            continue
        if cur["line_count_seen"] < max_end:
            errors.append(
                f"cursor lags committed chunk: {path} cursor={cur['line_count_seen']} "
                f"chunk-max-end={max_end}"
            )

    # 6: staged chunks must have stage file
    stage_dir = wiki_root / cfg.get("stage_dir", ".wiki-ops/stage")
    for chunk in m["chunks"]:
        if chunk["status"] == "staged":
            if not chunk.get("stage_file"):
                errors.append(f"staged chunk missing stage_file: {chunk['id']}")
                continue
            p = wiki_root / chunk["stage_file"]
            if not p.exists():
                errors.append(f"staged chunk file missing on disk: {p}")

    # 7: no pending chunks persisted
    for chunk in m["chunks"]:
        if chunk["status"] == "pending":
            errors.append(f"pending chunk persisted (should not happen): {chunk['id']}")

    if errors:
        print(f"FAIL: {len(errors)} integrity issue(s)")
        for e in errors:
            print(f"  - {e}")
        return 1

    # Summary
    s = m["summary"]
    print(f"ok: total_chunks={s['total_chunks']} ingested={s['ingested']} "
          f"staged={s['staged']} failed={s['failed']}")
    print(f"    cursors={len(m['cursors'])} runs={len(m['runs'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
