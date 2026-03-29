"""Tests for the correlation engine (using mocked MongoDB)."""
import pytest
from unittest.mock import MagicMock, patch
from datetime import datetime, timedelta
from app.correlation.engine import CorrelationEngine, is_error_line, is_recovery_line


def make_entry(service, level, message, ts_offset_sec=0):
    base = datetime(2024, 1, 15, 10, 0, 0)
    return {
        "service": service,
        "level": level,
        "message": message,
        "raw_line": message,
        "timestamp": base + timedelta(seconds=ts_offset_sec),
        "source_file": "test.log",
        "line_number": 1,
    }


@pytest.fixture
def mock_mongo():
    mongo = MagicMock()
    mongo.get_timeline.return_value = [
        make_entry("AuthService", "INFO", "Login successful", 0),
        make_entry("DatabaseService", "ERROR", "Connection timeout ETIMEDOUT", 5),
        make_entry("APIGateway", "ERROR", "Service unavailable: 503", 10),
        make_entry("PaymentService", "CRITICAL", "Payment failed: NullPointerException", 15),
        make_entry("DatabaseService", "INFO", "Reconnected to database", 60),
    ]
    return mongo


def test_error_detection():
    assert is_error_line("Connection timeout ETIMEDOUT") is True
    assert is_error_line("Login successful") is False
    assert is_error_line("Service crashed") is True


def test_recovery_detection():
    assert is_recovery_line("Service restarted") is True
    assert is_recovery_line("Connection error") is False


def test_correlate_returns_structure(mock_mongo):
    engine = CorrelationEngine(mongo=mock_mongo)
    result = engine.correlate("test-session")
    assert "events" in result
    assert "causal_chains" in result
    assert "anomalies" in result
    assert "service_health" in result


def test_causal_chains_detected(mock_mongo):
    engine = CorrelationEngine(mongo=mock_mongo)
    result = engine.correlate("test-session")
    # DatabaseService error at t=5, APIGateway at t=10 → chain expected
    chains = result["causal_chains"]
    services = [(c["from_service"], c["to_service"]) for c in chains]
    assert len(chains) >= 1


def test_service_health(mock_mongo):
    engine = CorrelationEngine(mongo=mock_mongo)
    result = engine.correlate("test-session")
    health = result["service_health"]
    assert "DatabaseService" in health
    assert health["DatabaseService"]["errors"] >= 1
