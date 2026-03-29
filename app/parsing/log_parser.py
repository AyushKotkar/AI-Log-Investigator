"""
Multi-format log parser.
Supports: syslog, Python logging, JSON logs, raw text, Apache/Nginx.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

import chardet
from dateutil import parser as dateutil_parser

from app.utils.models import LogLevel, ParsedLogEntry
from app.utils.logger import get_logger

logger = get_logger("parsing.log_parser")

# ── Timestamp patterns ────────────────────────────────────────────────────────
TS_PATTERNS = [
    # ISO 8601 with ms: 2024-01-15T12:34:56.789Z
    r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?",
    # Date + time: 2024/01/15 12:34:56
    r"\d{4}[/-]\d{2}[/-]\d{2} \d{2}:\d{2}:\d{2}",
    # Syslog: Jan 15 12:34:56
    r"[A-Za-z]{3}\s+\d{1,2} \d{2}:\d{2}:\d{2}",
    # Epoch ms: 1705320896123
    r"\b\d{13}\b",
    # Epoch s: 1705320896
    r"\b\d{10}\b",
]
TS_RE = re.compile("|".join(f"({p})" for p in TS_PATTERNS))

# ── Log level patterns ────────────────────────────────────────────────────────
LEVEL_RE = re.compile(
    r"\b(DEBUG|INFO|NOTICE|WARNING|WARN|ERROR|CRITICAL|FATAL|SEVERE|TRACE)\b",
    re.IGNORECASE,
)
LEVEL_MAP = {
    "DEBUG": LogLevel.DEBUG,
    "TRACE": LogLevel.DEBUG,
    "INFO": LogLevel.INFO,
    "NOTICE": LogLevel.INFO,
    "WARNING": LogLevel.WARNING,
    "WARN": LogLevel.WARNING,
    "ERROR": LogLevel.ERROR,
    "CRITICAL": LogLevel.CRITICAL,
    "FATAL": LogLevel.CRITICAL,
    "SEVERE": LogLevel.CRITICAL,
}

# ── Service / component extraction ───────────────────────────────────────────
SERVICE_RE = re.compile(
    r"\[([A-Za-z0-9_\-\.]+)\]|\b([A-Za-z0-9_\-]+(?:Service|Server|Agent|Worker|Manager|Handler|Client|API|DB|Cache))\b",
    re.IGNORECASE,
)


def _parse_timestamp(text: str) -> Optional[datetime]:
    m = TS_RE.search(text)
    if not m:
        return None
    raw = m.group(0)
    try:
        if re.fullmatch(r"\d{13}", raw):
            return datetime.utcfromtimestamp(int(raw) / 1000).replace(tzinfo=timezone.utc)
        if re.fullmatch(r"\d{10}", raw):
            return datetime.utcfromtimestamp(int(raw)).replace(tzinfo=timezone.utc)
        dt = dateutil_parser.parse(raw, fuzzy=True)
        if dt.tzinfo is None:
            return dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def _parse_level(text: str) -> LogLevel:
    m = LEVEL_RE.search(text)
    if m:
        return LEVEL_MAP.get(m.group(0).upper(), LogLevel.UNKNOWN)
    return LogLevel.UNKNOWN


def _parse_service(text: str) -> Optional[str]:
    m = SERVICE_RE.search(text)
    if m:
        return (m.group(1) or m.group(2)).strip()
    return None


def _detect_encoding(raw: bytes) -> str:
    result = chardet.detect(raw)
    return result.get("encoding") or "utf-8"


class LogParser:
    """Parses a file into a list of ParsedLogEntry objects."""

    def parse_file(self, path: Path, session_id: str) -> List[ParsedLogEntry]:
        suffix = path.suffix.lower()
        if suffix == ".json":
            return self._parse_json(path, session_id)
        else:
            return self._parse_text(path, session_id)

    # ── Text / syslog / Python log parser ────────────────────────────────────
    def _parse_text(self, path: Path, session_id: str) -> List[ParsedLogEntry]:
        try:
            raw = path.read_bytes()
            encoding = _detect_encoding(raw)
            content = raw.decode(encoding, errors="replace")
        except Exception as e:
            logger.warning(f"Cannot read {path}: {e}")
            return []

        entries: List[ParsedLogEntry] = []
        for lineno, line in enumerate(content.splitlines(), start=1):
            line = line.strip()
            if not line:
                continue
            entry = ParsedLogEntry(
                source_file=str(path),
                line_number=lineno,
                raw_line=line,
                timestamp=_parse_timestamp(line),
                level=_parse_level(line),
                service=_parse_service(line),
                message=line,
                session_id=session_id,
            )
            entries.append(entry)
        return entries

    # ── JSON log parser ───────────────────────────────────────────────────────
    def _parse_json(self, path: Path, session_id: str) -> List[ParsedLogEntry]:
        try:
            raw = path.read_bytes()
            encoding = _detect_encoding(raw)
            content = raw.decode(encoding, errors="replace")
        except Exception as e:
            logger.warning(f"Cannot read {path}: {e}")
            return []

        entries: List[ParsedLogEntry] = []
        # Support newline-delimited JSON and JSON arrays
        lines = content.strip().splitlines()

        # Try NDJSON first
        parsed_objects = []
        for line in lines:
            line = line.strip().lstrip(",").rstrip(",")
            if not line or line in ("[", "]"):
                continue
            try:
                parsed_objects.append(json.loads(line))
            except json.JSONDecodeError:
                pass

        # Fallback to full JSON array
        if not parsed_objects:
            try:
                obj = json.loads(content)
                if isinstance(obj, list):
                    parsed_objects = obj
                elif isinstance(obj, dict):
                    parsed_objects = [obj]
            except json.JSONDecodeError:
                # Fall back to text parsing
                return self._parse_text(path, session_id)

        for lineno, obj in enumerate(parsed_objects, start=1):
            if not isinstance(obj, dict):
                continue

            # Normalise common JSON log field names
            msg = (
                obj.get("message")
                or obj.get("msg")
                or obj.get("text")
                or obj.get("log")
                or str(obj)
            )
            raw_ts = (
                obj.get("timestamp")
                or obj.get("time")
                or obj.get("@timestamp")
                or obj.get("ts")
                or ""
            )
            raw_level = (
                obj.get("level")
                or obj.get("severity")
                or obj.get("log_level")
                or ""
            )
            svc = (
                obj.get("service")
                or obj.get("component")
                or obj.get("logger")
                or obj.get("source")
            )

            ts = _parse_timestamp(str(raw_ts)) if raw_ts else None
            level = LEVEL_MAP.get(str(raw_level).upper(), LogLevel.UNKNOWN)

            extra = {k: v for k, v in obj.items()
                     if k not in {"message", "msg", "text", "log",
                                  "timestamp", "time", "@timestamp", "ts",
                                  "level", "severity", "log_level",
                                  "service", "component", "logger", "source"}}

            entry = ParsedLogEntry(
                source_file=str(path),
                line_number=lineno,
                raw_line=str(obj),
                timestamp=ts,
                level=level,
                service=str(svc) if svc else _parse_service(msg),
                message=str(msg),
                extra=extra,
                session_id=session_id,
            )
            entries.append(entry)

        return entries
