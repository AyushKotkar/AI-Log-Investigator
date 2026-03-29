"""Tests for the log parser."""
import pytest
from pathlib import Path
from datetime import datetime
from app.parsing.log_parser import LogParser
from app.utils.models import LogLevel


@pytest.fixture
def parser():
    return LogParser()


@pytest.fixture
def sample_text_log(tmp_path):
    content = """\
2024-01-15T10:00:00Z INFO [AuthService] User login successful for user_id=42
2024-01-15T10:00:01Z ERROR [DatabaseService] Connection timeout after 30s: ETIMEDOUT
2024-01-15T10:00:02Z WARN [APIGateway] High latency detected: 2500ms
2024-01-15T10:00:03Z CRITICAL [PaymentService] Payment processing failed: NullPointerException
2024-01-15T10:00:04Z INFO [AuthService] Session token refreshed
"""
    f = tmp_path / "test.log"
    f.write_text(content)
    return f


@pytest.fixture
def sample_json_log(tmp_path):
    content = """\
{"timestamp": "2024-01-15T10:00:00Z", "level": "INFO", "service": "OrderService", "message": "Order created: ord_001"}
{"timestamp": "2024-01-15T10:00:01Z", "level": "ERROR", "service": "OrderService", "message": "Failed to reserve inventory"}
{"timestamp": "2024-01-15T10:00:02Z", "level": "CRITICAL", "service": "InventoryService", "message": "Database connection lost"}
"""
    f = tmp_path / "test.json"
    f.write_text(content)
    return f


def test_parse_text_log(parser, sample_text_log):
    entries = parser.parse_file(sample_text_log, session_id="test123")
    assert len(entries) == 5
    assert entries[0].level == LogLevel.INFO
    assert entries[1].level == LogLevel.ERROR
    assert entries[2].level == LogLevel.WARNING
    assert entries[3].level == LogLevel.CRITICAL


def test_parse_timestamps(parser, sample_text_log):
    entries = parser.parse_file(sample_text_log, session_id="test123")
    # First entry should have a timestamp
    ts = entries[0].timestamp
    assert ts is not None
    assert isinstance(ts, datetime)
    assert ts.year == 2024


def test_parse_json_log(parser, sample_json_log):
    entries = parser.parse_file(sample_json_log, session_id="test456")
    assert len(entries) == 3
    assert entries[0].service == "OrderService"
    assert entries[0].level == LogLevel.INFO
    assert entries[2].level == LogLevel.CRITICAL


def test_parse_service_extraction(parser, sample_text_log):
    entries = parser.parse_file(sample_text_log, session_id="test789")
    services = [e.service for e in entries if e.service]
    assert len(services) > 0


def test_parse_empty_file(parser, tmp_path):
    f = tmp_path / "empty.log"
    f.write_text("")
    entries = parser.parse_file(f, session_id="empty")
    assert entries == []


def test_parse_session_id(parser, sample_text_log):
    entries = parser.parse_file(sample_text_log, session_id="my-session")
    for e in entries:
        assert e.session_id == "my-session"
