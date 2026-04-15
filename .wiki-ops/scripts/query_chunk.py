#!/usr/bin/env python3
"""Print a chunk's state from manifest.json as JSON.

Usage: python query_chunk.py <chunk_id>
Exit codes:
  0 — found and printed
  4 — chunk not found
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from common import find_wiki_root, load_config  # noqa: E402
import manifest as mf  # noqa: E402


def main() -> int:
    if len(sys.argv) < 2:
        print("usage: query_chunk.py <chunk_id>", file=sys.stderr)
        return 2
    chunk_id = sys.argv[1]
    root = find_wiki_root(Path.cwd())
    cfg = load_config(root / ".wiki-ops" / "config.yaml")
    manifest_path = root / cfg.get("manifest_file", ".wiki-ops/manifest.json")
    m = mf.load(manifest_path)
    if m is None:
        print("manifest not found", file=sys.stderr)
        return 3
    chunk = mf.find_chunk(m, chunk_id)
    if chunk is None:
        print(f"chunk not found: {chunk_id}", file=sys.stderr)
        return 4
    print(json.dumps(chunk, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
