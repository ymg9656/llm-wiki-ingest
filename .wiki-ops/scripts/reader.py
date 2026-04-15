"""SessionReader — stateful iterator over jsonl session files.

Yields SessionItem objects one at a time. Each SessionItem corresponds to
all unread lines of a single jsonl file (a Claude Code session). A session
is never split across items — session atomicity is preserved.

Reader does NOT mutate manifest. Only commit-time cursor advance (by
Writer) makes progress visible. If Job crashes, the next run re-yields
the same items.
"""
from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, Optional

from common import count_lines, expand

log = logging.getLogger(__name__)


@dataclass
class SessionItem:
    path: Path              # absolute jsonl path
    project: str            # encoded project dir name (safe id)
    session_id: str         # jsonl stem
    start_line: int         # inclusive (0-based)
    end_line: int           # exclusive (line count at snapshot)
    first_ts: Optional[str]
    mtime: float
    sha256: str             # content hash at snapshot time

    @property
    def line_count(self) -> int:
        return self.end_line - self.start_line


def _sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _is_ops_session(path: Path, command_names: set[str]) -> bool:
    """True if the jsonl's first user event is a wiki-ops slash command.

    Used to skip subprocess sessions spawned by ingest_job itself so they do
    not get re-ingested on the next run (self-referential meta loop).
    """
    if not command_names:
        return False
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            for i, line in enumerate(f):
                if i > 30:
                    return False
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if obj.get("type") != "user":
                    continue
                msg = obj.get("message")
                content = msg.get("content") if isinstance(msg, dict) else msg
                text = ""
                if isinstance(content, str):
                    text = content
                elif isinstance(content, list):
                    for part in content:
                        if isinstance(part, dict):
                            text += str(part.get("text") or part.get("content") or "")
                for name in command_names:
                    if f"<command-name>/{name}</command-name>" in text:
                        return True
                return False
    except OSError:
        return False
    return False


def _first_timestamp(path: Path) -> Optional[str]:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                ts = obj.get("timestamp")
                if ts:
                    return ts
    except OSError:
        return None
    return None


def _decode_project(dir_name: str) -> str:
    s = dir_name.lstrip("-")
    parts = s.split("-")
    if len(parts) >= 2 and parts[0] == "Users":
        parts = parts[2:]
    return "-".join(parts) if parts else dir_name


def _project_total_lines(project_files: list[dict]) -> int:
    return sum(f["line_count"] for f in project_files)


class SessionReader:
    def __init__(self, config: dict, manifest: dict):
        self.config = config
        self.manifest = manifest
        self._queue: list[SessionItem] = []
        self._build_queue()

    def _build_queue(self) -> None:
        # Scan all files, gather facts, then order.
        per_project: dict[str, list[dict]] = {}
        excluded = set(self.config.get("project_exclude") or [])
        meta_commands = set(self.config.get("meta_session_commands") or [])
        meta_skipped = 0

        for root_spec in self.config.get("claude_roots", []):
            root = expand(root_spec)
            projects_dir = root / "projects"
            if not projects_dir.is_dir():
                continue
            for project in sorted(projects_dir.iterdir()):
                if not project.is_dir():
                    continue
                if project.name in excluded:
                    continue
                label = _decode_project(project.name)
                for jf in sorted(project.glob("*.jsonl")):
                    try:
                        st = jf.stat()
                    except FileNotFoundError:
                        continue
                    line_count = count_lines(jf)
                    if line_count == 0:
                        continue
                    if meta_commands and _is_ops_session(jf, meta_commands):
                        meta_skipped += 1
                        continue
                    cursor = self.manifest["cursors"].get(str(jf))
                    seen = cursor["line_count_seen"] if cursor else 0

                    # Truncate/rewrite safety
                    if cursor and line_count < seen:
                        raise RuntimeError(
                            f"cursor regression: {jf} has {line_count} lines "
                            f"but cursor seen {seen}. Manual intervention required."
                        )
                    if seen >= line_count:
                        continue  # nothing new

                    first_ts = _first_timestamp(jf) if not cursor else cursor.get("first_ts")
                    per_project.setdefault(label, []).append({
                        "path": jf,
                        "session_id": jf.stem,
                        "start": seen,
                        "end": line_count,
                        "first_ts": first_ts,
                        "mtime": st.st_mtime,
                        "line_count": line_count - seen,
                    })

        if meta_skipped:
            log.info("skipped %d wiki-ops meta session(s) (first message matched %s)",
                     meta_skipped, sorted(meta_commands))

        # Sort projects by TOTAL pending lines ascending (smallest first)
        ordered_projects = sorted(
            per_project.items(),
            key=lambda kv: (_project_total_lines(kv[1]), kv[0]),
        )
        for label, files in ordered_projects:
            # Within project: chronological by first_ts
            files.sort(key=lambda f: (f["first_ts"] or "", f["session_id"]))
            for f in files:
                path = f["path"]
                item = SessionItem(
                    path=path,
                    project=label,
                    session_id=f["session_id"],
                    start_line=f["start"],
                    end_line=f["end"],
                    first_ts=f["first_ts"],
                    mtime=f["mtime"],
                    sha256=_sha256_of(path),
                )
                self._queue.append(item)

    def plan(self) -> list[SessionItem]:
        """Return a snapshot of queued items (used for dry-run)."""
        return list(self._queue)

    def read(self) -> Optional[SessionItem]:
        if not self._queue:
            return None
        return self._queue.pop(0)

    def __iter__(self) -> Iterator[SessionItem]:
        while True:
            item = self.read()
            if item is None:
                return
            yield item
