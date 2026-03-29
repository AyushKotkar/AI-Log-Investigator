"""Tests for the log chunker."""
import pytest
from datetime import datetime, timedelta
from app.parsing.chunker import LogChunker
from app.utils.models import ParsedLogEntry, LogLevel


def make_entry(i: int, ts=None, service="svc", session_id="s1") -> ParsedLogEntry:
    return ParsedLogEntry(
        source_file="test.log",
        line_number=i,
        raw_line=f"Line {i}",
        timestamp=ts,
        level=LogLevel.INFO,
        service=service,
        message=f"Message {i}",
        session_id=session_id,
    )


def test_time_window_chunking():
    chunker = LogChunker(chunk_size=10, overlap=2, time_window_minutes=1)
    base = datetime(2024, 1, 15, 10, 0, 0)
    entries = [make_entry(i, ts=base + timedelta(seconds=i * 10)) for i in range(20)]
    chunks = chunker.chunk(entries)
    assert len(chunks) > 0
    # All entries covered
    total = sum(len(c.entries) for c in chunks)
    assert total == 20


def test_sliding_window_fallback():
    chunker = LogChunker(chunk_size=5, overlap=1)
    entries = [make_entry(i) for i in range(25)]  # No timestamps
    chunks = chunker.chunk(entries)
    assert len(chunks) > 0


def test_chunk_has_text():
    chunker = LogChunker(chunk_size=5)
    entries = [make_entry(i, ts=datetime(2024, 1, 15)) for i in range(5)]
    chunks = chunker.chunk(entries)
    for c in chunks:
        assert c.text != ""


def test_chunk_metadata():
    chunker = LogChunker()
    entries = [make_entry(i, ts=datetime(2024, 1, 15)) for i in range(10)]
    chunks = chunker.chunk(entries)
    for c in chunks:
        assert "num_entries" in c.metadata
        assert c.session_id == "s1"


def test_empty_input():
    chunker = LogChunker()
    chunks = chunker.chunk([])
    assert chunks == []
