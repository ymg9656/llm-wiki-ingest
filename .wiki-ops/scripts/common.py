"""Shared utilities for the ingest pipeline."""
from __future__ import annotations

import datetime as dt
import os
from pathlib import Path

import yaml  # type: ignore


def expand(p: str | os.PathLike) -> Path:
    return Path(os.path.expanduser(os.path.expandvars(str(p))))


def count_lines(path: Path) -> int:
    n = 0
    with open(path, "rb") as f:
        for _ in f:
            n += 1
    return n


def load_config(path: Path) -> dict:
    with open(path) as f:
        return yaml.safe_load(f) or {}


def now_iso() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def now_compact() -> str:
    return dt.datetime.now().strftime("%Y%m%d-%H%M%S")


def find_wiki_root(start: Path) -> Path:
    """Walk up from start until a directory containing .wiki-ops is found."""
    cur = start.resolve()
    for _ in range(10):
        if (cur / ".wiki-ops").is_dir():
            return cur
        if cur.parent == cur:
            break
        cur = cur.parent
    raise RuntimeError(f"wiki root (.wiki-ops) not found from {start}")
