"""Parse a Claude Code JSONL session line into extracted events.

A JSONL session contains many event types; we keep only:
  - user prompts (message.content as str)
  - assistant text blocks (skip 'thinking' blocks)
  - assistant tool_use blocks (name + compact input summary)

Everything else (permission-mode, file-history-snapshot, attachment,
tool_result user messages, system, custom-title, agent-name) is noise
and gets dropped at extraction time.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

MAX_TEXT = 800
MAX_BASH = 400


@dataclass
class Event:
    ts: str          # HH:MM
    kind: str        # 'user' | 'assistant' | 'tool'
    title: str       # for 'tool': tool name; else ''
    body: str


def _hhmm(ts: str) -> str:
    # timestamps are ISO 8601 with Z; split out HH:MM in local-insensitive way
    if not ts or "T" not in ts:
        return "??:??"
    tail = ts.split("T", 1)[1]
    return tail[:5]


def _truncate(text: str, limit: int) -> str:
    if text is None:
        return ""
    text = text.strip()
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + " …(truncated)"


def _tool_summary(name: str, inp: Any) -> str:
    if not isinstance(inp, dict):
        return ""
    if name in ("Edit", "Write", "Read", "NotebookEdit"):
        path = inp.get("file_path") or inp.get("path") or ""
        return f"path: {path}"
    if name == "Bash":
        cmd = inp.get("command", "")
        return f"$ {_truncate(cmd, MAX_BASH)}"
    if name == "Glob":
        return f"pattern: {inp.get('pattern','')}"
    if name == "Grep":
        pat = inp.get("pattern", "")
        path = inp.get("path", "")
        return f"pattern: {pat}" + (f"  path: {path}" if path else "")
    if name in ("WebFetch", "WebSearch"):
        return inp.get("url") or inp.get("query", "")
    if name == "TodoWrite":
        todos = inp.get("todos", [])
        return f"{len(todos)} todos"
    if name == "Task" or name == "Agent":
        return inp.get("description") or _truncate(inp.get("prompt", ""), 200)
    if name.startswith("mcp__"):
        # MCP tool — show top-level keys only to avoid dumping payloads
        keys = ", ".join(sorted(inp.keys()))
        return f"args: {{{keys}}}"
    # Fallback: compact keys
    keys = ", ".join(sorted(inp.keys()))
    return f"args: {{{keys}}}"


def parse_line(line: str) -> list[Event]:
    """Parse one JSONL line. Returns 0+ events."""
    line = line.strip()
    if not line:
        return []
    try:
        obj = json.loads(line)
    except json.JSONDecodeError:
        return []

    t = obj.get("type")
    ts = _hhmm(obj.get("timestamp", ""))

    if t == "user":
        msg = obj.get("message") or {}
        content = msg.get("content")
        if isinstance(content, str):
            body = _truncate(content, MAX_TEXT)
            if not body:
                return []
            return [Event(ts=ts, kind="user", title="", body=body)]
        # list form: usually tool_result — skip (redundant with tool_use)
        return []

    if t == "assistant":
        msg = obj.get("message") or {}
        content = msg.get("content")
        if not isinstance(content, list):
            return []
        events: list[Event] = []
        for block in content:
            if not isinstance(block, dict):
                continue
            btype = block.get("type")
            if btype == "text":
                text = _truncate(block.get("text", ""), MAX_TEXT)
                if text:
                    events.append(Event(ts=ts, kind="assistant", title="", body=text))
            elif btype == "tool_use":
                name = block.get("name", "?")
                summary = _tool_summary(name, block.get("input"))
                events.append(Event(ts=ts, kind="tool", title=name, body=summary))
            # skip 'thinking', 'redacted_thinking'
        return events

    # drop: permission-mode, file-history-snapshot, attachment,
    # system, custom-title, agent-name
    return []


def events_to_markdown(events: list[Event]) -> str:
    out: list[str] = []
    for e in events:
        if e.kind == "tool":
            out.append(f"### [{e.ts}] tool `{e.title}`")
            if e.body:
                out.append(e.body)
        else:
            out.append(f"### [{e.ts}] {e.kind}")
            if e.body:
                out.append(e.body)
        out.append("")
    return "\n".join(out)


def decode_project_name(project_dir_name: str) -> str:
    """Decode '-Users-lee9656-workspace-foo' → 'workspace-foo'.

    Claude Code encodes absolute paths by replacing '/' with '-'. The
    forward is lossy (a path containing '-' is ambiguous), so we keep
    the decoded label as a single token and only strip the leading
    '-Users-<user>-' prefix.
    """
    s = project_dir_name.lstrip("-")
    parts = s.split("-")
    if len(parts) >= 2 and parts[0] == "Users":
        parts = parts[2:]
    return "-".join(parts) if parts else project_dir_name
