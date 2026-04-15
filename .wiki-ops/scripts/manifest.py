"""manifest.json — single source of truth for the ingest pipeline.

Schema (version 2):
{
  "version": 2,
  "created_at": "...",
  "config": { ... snapshot of relevant config ... },
  "cursors": {
    "<abs jsonl path>": {
      "project": "workspace-slack",
      "line_count_seen": 25,
      "mtime_seen": 1775800760.24,
      "sha256_at_seen": "...",
      "first_ts": "...",
      "last_chunk_id": "chunk-..."
    }
  },
  "chunks": [
    {
      "id": "chunk-YYYYMMDD-HHMMSS-NNNN",
      "created_at": "...",
      "project": "workspace-slack",
      "sources": [{"path": "...", "line_range": [start, end]}],
      "total_lines": 39,
      "event_count": 18,
      "status": "pending" | "staged" | "ingested" | "failed",
      "stage_file": ".wiki-ops/stage/...",
      "staged_at": null,
      "ingested_at": null,
      "raw_sessions_created": [],
      "notes_touched": [],
      "error": null,
      "retry_count": 0
    }
  ],
  "runs": [
    {
      "run_id": "run-YYYYMMDD-HHMMSS",
      "started_at": "...",
      "ended_at": "...",
      "processed_chunks": 12,
      "failed_chunks": 0,
      "status": "completed" | "aborted" | "running",
      "reason": "reader-exhausted" | "fail-fast" | "timeout"
    }
  ],
  "summary": { "total_chunks": 12, "pending": 0, "staged": 0, "ingested": 12, "failed": 0 }
}
"""
from __future__ import annotations

import json
import os
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Optional

from common import now_iso

VERSION = 2


class ManifestLockError(RuntimeError):
    pass


@contextmanager
def lock(path: Path, timeout: float = 30.0) -> Iterator[None]:
    """Best-effort O_EXCL lock. Stale locks (>1h) are removed."""
    lock_path = path.with_suffix(path.suffix + ".lock")
    waited = 0.0
    while True:
        try:
            fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            break
        except FileExistsError:
            if lock_path.exists():
                age = time.time() - lock_path.stat().st_mtime
                if age > 3600:
                    lock_path.unlink(missing_ok=True)
                    continue
            if waited >= timeout:
                raise ManifestLockError(f"manifest lock held: {lock_path}")
            time.sleep(0.5)
            waited += 0.5
    try:
        yield
    finally:
        lock_path.unlink(missing_ok=True)


def empty_manifest(config_snapshot: dict) -> dict:
    return {
        "version": VERSION,
        "created_at": now_iso(),
        "config": config_snapshot,
        "cursors": {},
        "chunks": [],
        "runs": [],
        "summary": {
            "total_chunks": 0,
            "pending": 0,
            "staged": 0,
            "ingested": 0,
            "failed": 0,
        },
    }


def load(path: Path) -> Optional[dict]:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text())
    except json.JSONDecodeError:
        bak = path.with_suffix(path.suffix + ".bak")
        if bak.exists():
            data = json.loads(bak.read_text())
        else:
            raise
    if data.get("version") != VERSION:
        raise RuntimeError(f"unsupported manifest version: {data.get('version')}")
    return data


def save(path: Path, manifest: dict) -> None:
    """Atomic write: temp → fsync → rename. Keeps .bak of previous version."""
    path.parent.mkdir(parents=True, exist_ok=True)
    bak = path.with_suffix(path.suffix + ".bak")
    if path.exists():
        bak.write_bytes(path.read_bytes())
    recompute_summary(manifest)
    tmp = path.with_suffix(path.suffix + ".tmp")
    data = json.dumps(manifest, indent=2, ensure_ascii=False)
    tmp.write_text(data)
    with open(tmp, "rb") as f:
        os.fsync(f.fileno())
    os.replace(tmp, path)


def recompute_summary(manifest: dict) -> None:
    counts = {"pending": 0, "staged": 0, "ingested": 0, "failed": 0}
    for c in manifest["chunks"]:
        st = c.get("status", "pending")
        if st in counts:
            counts[st] += 1
    manifest["summary"] = {
        "total_chunks": len(manifest["chunks"]),
        **counts,
    }


# ---- Query helpers -------------------------------------------------------

def find_chunk(manifest: dict, chunk_id: str) -> Optional[dict]:
    for c in manifest["chunks"]:
        if c["id"] == chunk_id:
            return c
    return None


def cursor_for(manifest: dict, path: str) -> Optional[dict]:
    return manifest["cursors"].get(path)


def set_cursor(
    manifest: dict,
    path: str,
    *,
    project: str,
    line_count_seen: int,
    mtime_seen: float,
    sha256_at_seen: str,
    first_ts: Optional[str],
    last_chunk_id: Optional[str],
) -> None:
    manifest["cursors"][path] = {
        "project": project,
        "line_count_seen": line_count_seen,
        "mtime_seen": mtime_seen,
        "sha256_at_seen": sha256_at_seen,
        "first_ts": first_ts,
        "last_chunk_id": last_chunk_id,
    }


def advance_cursor(manifest: dict, path: str, new_line_count: int, chunk_id: str) -> None:
    cur = manifest["cursors"].get(path)
    if cur is None:
        raise KeyError(f"no cursor for {path}")
    if new_line_count < cur["line_count_seen"]:
        raise ValueError(
            f"cursor regression for {path}: "
            f"{cur['line_count_seen']} → {new_line_count}"
        )
    cur["line_count_seen"] = new_line_count
    cur["last_chunk_id"] = chunk_id


def append_chunk(manifest: dict, chunk: dict) -> None:
    manifest["chunks"].append(chunk)


def start_run(manifest: dict, run_id: str) -> dict:
    run = {
        "run_id": run_id,
        "started_at": now_iso(),
        "ended_at": None,
        "processed_chunks": 0,
        "failed_chunks": 0,
        "status": "running",
        "reason": None,
    }
    manifest["runs"].append(run)
    return run


def end_run(manifest: dict, run_id: str, *, status: str, reason: str) -> None:
    for r in manifest["runs"]:
        if r["run_id"] == run_id:
            r["ended_at"] = now_iso()
            r["status"] = status
            r["reason"] = reason
            return
    raise KeyError(f"run not found: {run_id}")
