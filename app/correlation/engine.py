"""
Correlation engine.
Detects causal chains, failure propagation, and anomalies across services.
"""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from app.utils.models import LogLevel
from app.embeddings.mongo_store import MongoStore
from app.utils.logger import get_logger

logger = get_logger("correlation.engine")

# Patterns that indicate something notable
ERROR_PATTERNS = [
    re.compile(r"\b(error|exception|fail(?:ed|ure)?|crash(?:ed)?|timeout|unavailable|refused|panic)\b", re.I),
    re.compile(r"\b(OOM|out of memory|killed|sigterm|segfault)\b", re.I),
    re.compile(r"\b(connection (?:refused|reset|timed out)|ECONNREFUSED|ETIMEDOUT)\b", re.I),
]

RECOVERY_PATTERNS = [
    re.compile(r"\b(recovered|restarted|reconnected|healthy|started|ready)\b", re.I),
]


def is_error_line(text: str) -> bool:
    return any(p.search(text) for p in ERROR_PATTERNS)


def is_recovery_line(text: str) -> bool:
    return any(p.search(text) for p in RECOVERY_PATTERNS)


class CorrelationEngine:
    """Analyses log entries across services to infer causal relationships."""

    def __init__(self, mongo: MongoStore) -> None:
        self.mongo = mongo

    def correlate(self, session_id: str) -> Dict[str, Any]:
        """
        Main correlation entry point.
        Returns a dict with:
          - events: sorted list of notable events
          - causal_chains: list of inferred chains
          - anomalies: detected anomaly windows
          - service_health: per-service error tallies
        """
        entries = self.mongo.get_timeline(session_id, limit=5000)
        if not entries:
            return {"events": [], "causal_chains": [], "anomalies": [], "service_health": {}}

        events = self._extract_events(entries)
        chains = self._infer_chains(events)
        anomalies = self._detect_anomalies(entries)
        health = self._service_health(entries)

        return {
            "events": events[:50],
            "causal_chains": chains,
            "anomalies": anomalies,
            "service_health": health,
        }

    # ── Event extraction ──────────────────────────────────────────────────────
    def _extract_events(self, entries: List[Dict]) -> List[Dict]:
        events = []
        for e in entries:
            msg = e.get("message", e.get("raw_line", ""))
            if is_error_line(msg) or e.get("level") in ("ERROR", "CRITICAL", "WARNING"):
                events.append({
                    "timestamp": e.get("timestamp"),
                    "service": e.get("service") or "unknown",
                    "level": e.get("level", "UNKNOWN"),
                    "message": msg[:300],
                    "source_file": e.get("source_file", ""),
                    "line_number": e.get("line_number", 0),
                    "is_error": True,
                    "is_recovery": is_recovery_line(msg),
                })
        # Sort by timestamp
        events.sort(key=lambda x: x["timestamp"] or datetime.min)
        return events

    # ── Causal chain inference ────────────────────────────────────────────────
    def _infer_chains(self, events: List[Dict]) -> List[Dict]:
        """
        Simple heuristic: if Service A has an error and within N seconds
        Service B also has an error, infer A→B causation.
        """
        chains = []
        window_sec = 30
        for i, ev_a in enumerate(events):
            ts_a: Optional[datetime] = ev_a["timestamp"]
            if ts_a is None or not ev_a["is_error"]:
                continue
            for ev_b in events[i + 1 :]:
                ts_b: Optional[datetime] = ev_b["timestamp"]
                if ts_b is None:
                    continue
                if (ts_b - ts_a).total_seconds() > window_sec:
                    break
                if ev_b["service"] != ev_a["service"] and ev_b["is_error"]:
                    chains.append({
                        "from_service": ev_a["service"],
                        "to_service": ev_b["service"],
                        "from_time": ts_a.isoformat() if ts_a else "",
                        "to_time": ts_b.isoformat() if ts_b else "",
                        "from_message": ev_a["message"],
                        "to_message": ev_b["message"],
                        "delay_sec": round((ts_b - ts_a).total_seconds(), 2),
                    })
        # Deduplicate by service pair
        seen = set()
        deduped = []
        for c in chains:
            key = (c["from_service"], c["to_service"])
            if key not in seen:
                seen.add(key)
                deduped.append(c)
        return deduped

    # ── Anomaly detection ─────────────────────────────────────────────────────
    def _detect_anomalies(self, entries: List[Dict]) -> List[Dict]:
        """
        Sliding window anomaly detection:
        Flag any 60-second window with unusually high error rate.
        """
        if not entries:
            return []

        # Group by minute
        minute_counts: Dict[str, Dict[str, int]] = defaultdict(lambda: {"total": 0, "errors": 0})
        for e in entries:
            ts: Optional[datetime] = e.get("timestamp")
            if ts is None:
                continue
            minute_key = ts.strftime("%Y-%m-%dT%H:%M")
            minute_counts[minute_key]["total"] += 1
            if e.get("level") in ("ERROR", "CRITICAL"):
                minute_counts[minute_key]["errors"] += 1

        if not minute_counts:
            return []

        # Calculate global average error rate
        total_errors = sum(v["errors"] for v in minute_counts.values())
        total_windows = len(minute_counts)
        avg_errors = total_errors / total_windows if total_windows else 0

        anomalies = []
        for minute, counts in sorted(minute_counts.items()):
            if counts["errors"] > max(avg_errors * 2, 3):
                anomalies.append({
                    "window": minute,
                    "error_count": counts["errors"],
                    "total_count": counts["total"],
                    "error_rate_pct": round(counts["errors"] / max(counts["total"], 1) * 100, 1),
                    "severity": "HIGH" if counts["errors"] > avg_errors * 4 else "MEDIUM",
                })

        return anomalies

    # ── Service health ────────────────────────────────────────────────────────
    def _service_health(self, entries: List[Dict]) -> Dict[str, Dict]:
        health: Dict[str, Dict[str, int]] = defaultdict(
            lambda: {"total": 0, "errors": 0, "warnings": 0, "info": 0}
        )
        for e in entries:
            svc = e.get("service") or "unknown"
            level = e.get("level", "UNKNOWN")
            health[svc]["total"] += 1
            if level in ("ERROR", "CRITICAL"):
                health[svc]["errors"] += 1
            elif level == "WARNING":
                health[svc]["warnings"] += 1
            elif level == "INFO":
                health[svc]["info"] += 1
        return dict(health)
