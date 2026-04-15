"""EventProcessor — SessionItem → ProcessedItem.

Reads the requested line range from the source jsonl, parses events via
extract.parse_line, applies secret masking, and emits a markdown block
for downstream packing.
"""
from __future__ import annotations

from dataclasses import dataclass

import extract
import mask as mask_mod
from reader import SessionItem


@dataclass
class ProcessedItem:
    source: SessionItem
    event_count: int
    markdown: str            # per-session markdown block (masked)
    total_lines: int         # source line count for packing accounting


class EventProcessor:
    def __init__(self, secret_patterns: list[dict]):
        self._masker = mask_mod.Masker(secret_patterns or [])

    def process(self, item: SessionItem) -> ProcessedItem:
        events: list[extract.Event] = []
        with open(item.path, "r", encoding="utf-8", errors="replace") as f:
            for i, line in enumerate(f):
                if i < item.start_line:
                    continue
                if i >= item.end_line:
                    break
                events.extend(extract.parse_line(line))

        body = extract.events_to_markdown(events)
        body = self._masker.mask(body)

        header = (
            f"\n## session {item.session_id}\n"
            f"_source: `{item.path}`  "
            f"lines [{item.start_line}, {item.end_line})_\n\n"
        )
        markdown = header + body

        return ProcessedItem(
            source=item,
            event_count=len(events),
            markdown=markdown,
            total_lines=item.line_count,
        )
