"""Shared data models (Pydantic) used across the entire pipeline."""
from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional
from uuid import uuid4

from pydantic import BaseModel, Field


class LogLevel(str, Enum):
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"
    UNKNOWN = "UNKNOWN"


class ParsedLogEntry(BaseModel):
    """A single normalised log line."""
    id: str = Field(default_factory=lambda: str(uuid4()))
    source_file: str
    line_number: int
    raw_line: str
    timestamp: Optional[datetime] = None
    level: LogLevel = LogLevel.UNKNOWN
    service: Optional[str] = None
    message: str = ""
    extra: Dict[str, Any] = Field(default_factory=dict)
    session_id: str = ""


class LogChunk(BaseModel):
    """A semantic chunk of log entries used for embedding."""
    id: str = Field(default_factory=lambda: str(uuid4()))
    session_id: str
    source_file: str
    start_line: int
    end_line: int
    start_time: Optional[datetime] = None
    end_time: Optional[datetime] = None
    service: Optional[str] = None
    entries: List[ParsedLogEntry] = Field(default_factory=list)
    text: str = ""            # Combined text for embedding
    metadata: Dict[str, Any] = Field(default_factory=dict)


class RCAReport(BaseModel):
    """Final root-cause analysis report."""
    session_id: str
    generated_at: datetime = Field(default_factory=datetime.utcnow)
    root_cause: str
    evidence: List[Dict[str, Any]] = Field(default_factory=list)
    timeline: List[Dict[str, Any]] = Field(default_factory=list)
    affected_services: List[str] = Field(default_factory=list)
    confidence_score: float = 0.0
    anomalies: List[Dict[str, Any]] = Field(default_factory=list)
    recommendations: List[str] = Field(default_factory=list)
    raw_query: str = ""
    raw_response: str = ""


class QueryResult(BaseModel):
    """Response returned to the user / API."""
    query: str
    answer: str
    sources: List[Dict[str, Any]] = Field(default_factory=list)
    confidence: float = 0.0
    response_time_ms: float = 0.0
    session_id: str = ""
    report_path: Optional[str] = None


class IngestionResult(BaseModel):
    """Summary of the ingestion pipeline run."""
    session_id: str
    zip_path: str
    extracted_files: List[str] = Field(default_factory=list)
    total_log_entries: int = 0
    total_chunks: int = 0
    errors: List[str] = Field(default_factory=list)
    duration_seconds: float = 0.0
