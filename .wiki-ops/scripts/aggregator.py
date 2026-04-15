"""ChunkAggregator — packs ProcessedItems into Chunks of ~target lines.

Rules:
  - Same project only. Project boundary closes current chunk.
  - Target: target_lines (default 1000), tolerance: target * tolerance_ratio.
  - A single item that already exceeds target is emitted as its own chunk.
  - Session atomicity: an item is never split across chunks.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from processor import ProcessedItem


@dataclass
class Chunk:
    project: str
    items: list[ProcessedItem] = field(default_factory=list)

    @property
    def total_lines(self) -> int:
        return sum(it.total_lines for it in self.items)

    @property
    def event_count(self) -> int:
        return sum(it.event_count for it in self.items)

    @property
    def source_count(self) -> int:
        return len(self.items)


class ChunkAggregator:
    def __init__(self, target_lines: int = 1000, tolerance: float = 1.2):
        self.target = target_lines
        self.ceiling = int(target_lines * tolerance)
        self._open: Optional[Chunk] = None

    def add(self, item: ProcessedItem) -> Optional[Chunk]:
        """Add item. Returns a completed Chunk if one is ready, else None."""
        if self._open is None:
            self._open = Chunk(project=item.source.project, items=[item])
            if self._open.total_lines >= self.target:
                return self._flush_open()
            return None

        if self._open.project != item.source.project:
            flushed = self._flush_open()
            self._open = Chunk(project=item.source.project, items=[item])
            if self._open.total_lines >= self.target:
                # Start chunk already exceeds; it will flush on next add or flush().
                pass
            return flushed

        projected = self._open.total_lines + item.total_lines
        if projected > self.ceiling:
            flushed = self._flush_open()
            self._open = Chunk(project=item.source.project, items=[item])
            return flushed

        self._open.items.append(item)
        if self._open.total_lines >= self.target:
            return self._flush_open()
        return None

    def flush(self) -> Optional[Chunk]:
        return self._flush_open()

    def _flush_open(self) -> Optional[Chunk]:
        if self._open is None or not self._open.items:
            self._open = None
            return None
        c = self._open
        self._open = None
        return c
