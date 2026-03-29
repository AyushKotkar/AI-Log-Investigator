"""
Intelligent log chunker.
Splits parsed log entries into semantic chunks using:
 - Time-window grouping (entries within N minutes → one chunk)
 - Service-level grouping
 - Fixed-size sliding window (fallback)
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import List, Optional

from app.utils.models import LogChunk, ParsedLogEntry
from app.utils.logger import get_logger

logger = get_logger("parsing.chunker")


class LogChunker:
    def __init__(
        self,
        chunk_size: int = 50,
        overlap: int = 10,
        time_window_minutes: int = 5,
    ) -> None:
        self.chunk_size = chunk_size
        self.overlap = overlap
        self.time_window = timedelta(minutes=time_window_minutes)

    def chunk(self, entries: List[ParsedLogEntry]) -> List[LogChunk]:
        if not entries:
            return []

        # Prefer time-window chunking if timestamps are available
        has_timestamps = sum(1 for e in entries if e.timestamp is not None)
        if has_timestamps / max(len(entries), 1) > 0.5:
            chunks = self._time_window_chunk(entries)
        else:
            chunks = self._sliding_window_chunk(entries)

        logger.info(f"Chunked {len(entries)} entries → {len(chunks)} chunks")
        return chunks

    # ── Time-window chunking ──────────────────────────────────────────────────
    def _time_window_chunk(self, entries: List[ParsedLogEntry]) -> List[LogChunk]:
        # Sort by timestamp, put None-ts entries at the front
        sorted_entries = sorted(
            entries, key=lambda e: e.timestamp or datetime.min.replace(tzinfo=timezone.utc)
        )
        chunks: List[LogChunk] = []
        window: List[ParsedLogEntry] = []
        window_start: Optional[datetime] = None

        def flush(w: List[ParsedLogEntry]) -> None:
            if not w:
                return
            chunk = self._make_chunk(w)
            chunks.append(chunk)

        for entry in sorted_entries:
            ts = entry.timestamp
            if ts is None:
                window.append(entry)
                continue

            if window_start is None:
                window_start = ts

            if ts - window_start > self.time_window and window:
                flush(window)
                window = [entry]
                window_start = ts
            else:
                window.append(entry)

        flush(window)
        return chunks

    # ── Sliding-window chunking (fallback) ────────────────────────────────────
    def _sliding_window_chunk(self, entries: List[ParsedLogEntry]) -> List[LogChunk]:
        chunks: List[LogChunk] = []
        step = max(1, self.chunk_size - self.overlap)
        for i in range(0, len(entries), step):
            window = entries[i : i + self.chunk_size]
            if window:
                chunks.append(self._make_chunk(window))
        return chunks

    # ── Chunk factory ─────────────────────────────────────────────────────────
    def _make_chunk(self, entries: List[ParsedLogEntry]) -> LogChunk:
        timestamps = [e.timestamp for e in entries if e.timestamp]
        services = list({e.service for e in entries if e.service})
        text = "\n".join(e.raw_line for e in entries)

        return LogChunk(
            session_id=entries[0].session_id if entries else "",
            source_file=entries[0].source_file if entries else "",
            start_line=entries[0].line_number if entries else 0,
            end_line=entries[-1].line_number if entries else 0,
            start_time=min(timestamps) if timestamps else None,
            end_time=max(timestamps) if timestamps else None,
            service=services[0] if len(services) == 1 else None,
            entries=entries,
            text=text,
            metadata={
                "services": services,
                "num_entries": len(entries),
                "has_errors": any(
                    e.level.value in {"ERROR", "CRITICAL"} for e in entries
                ),
            },
        )
