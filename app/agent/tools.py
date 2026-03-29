"""
LangChain-compatible tools for the RCA agent.
Each tool wraps a specific capability (vector search, metadata query, correlation).
"""
from __future__ import annotations

import json
from typing import Any, Optional, Type

from langchain.tools import BaseTool
from pydantic import BaseModel, Field

from app.retrieval.retriever import HybridRetriever
from app.embeddings.mongo_store import MongoStore
from app.correlation.engine import CorrelationEngine
from app.utils.logger import get_logger

logger = get_logger("agent.tools")


# ── Tool input schemas ────────────────────────────────────────────────────────

class LogSearchInput(BaseModel):
    query: str = Field(description="Natural language query to search logs semantically")
    filter_errors: bool = Field(False, description="If True, restrict to error chunks only")


class MetadataQueryInput(BaseModel):
    level: Optional[str] = Field(None, description="Log level filter: DEBUG|INFO|WARNING|ERROR|CRITICAL")
    service: Optional[str] = Field(None, description="Service/component name to filter by")
    keyword: Optional[str] = Field(None, description="Keyword to search in log messages")
    limit: int = Field(20, description="Max number of entries to return")


class CorrelationInput(BaseModel):
    dummy: str = Field("run", description="Trigger the correlation analysis")


# ── Tool implementations ──────────────────────────────────────────────────────

class LogSearchTool(BaseTool):
    """Semantic vector search over ingested log chunks."""
    name: str = "log_search_tool"
    description: str = (
        "Search ingested logs semantically. Use for questions like "
        "'what errors occurred', 'find timeout logs', 'why did X fail'. "
        "Returns relevant log excerpts with source file and line references."
    )
    args_schema: Type[BaseModel] = LogSearchInput

    retriever: Any = Field(exclude=True)
    session_id: str = Field(exclude=True)

    class Config:
        arbitrary_types_allowed = True

    def _run(self, query: str, filter_errors: bool = False) -> str:
        results = self.retriever.retrieve(
            query=query,
            session_id=self.session_id,
            filter_errors=filter_errors,
        )
        if not results:
            return "No relevant log chunks found for this query."
        lines = []
        for i, r in enumerate(results[:8], 1):
            ts = r.get("start_time", "")
            svc = r.get("service", "unknown")
            src = r.get("source_file", "")
            start_l = r.get("start_line", 0)
            end_l = r.get("end_line", 0)
            score = r.get("score", 0.0)
            text = r.get("text", "")[:500]
            lines.append(
                f"[{i}] Score={score:.3f} | {svc} | {src}:{start_l}-{end_l} | {ts}\n{text}\n"
            )
        return "\n".join(lines)

    async def _arun(self, *args: Any, **kwargs: Any) -> str:
        return self._run(*args, **kwargs)


class MetadataQueryTool(BaseTool):
    """Structured MongoDB query for exact log filtering."""
    name: str = "metadata_query_tool"
    description: str = (
        "Query the structured log database by level, service, or keyword. "
        "Use this to get exact counts, filter by severity, or find entries from a specific service."
    )
    args_schema: Type[BaseModel] = MetadataQueryInput

    mongo: Any = Field(exclude=True)
    session_id: str = Field(exclude=True)

    class Config:
        arbitrary_types_allowed = True

    def _run(
        self,
        level: Optional[str] = None,
        service: Optional[str] = None,
        keyword: Optional[str] = None,
        limit: int = 20,
    ) -> str:
        results = self.mongo.query(
            session_id=self.session_id,
            level=level,
            service=service,
            keyword=keyword,
            limit=limit,
        )
        if not results:
            return "No matching log entries found."
        lines = [f"Found {len(results)} entries:"]
        for r in results[:15]:
            ts = str(r.get("timestamp", ""))[:19]
            lvl = r.get("level", "?")
            svc = r.get("service", "?")
            msg = r.get("message", r.get("raw_line", ""))[:200]
            src = r.get("source_file", "")
            ln = r.get("line_number", 0)
            lines.append(f"  [{ts}] {lvl} | {svc} | {src}:{ln} → {msg}")
        if len(results) > 15:
            lines.append(f"  ... and {len(results) - 15} more.")
        return "\n".join(lines)

    async def _arun(self, *args: Any, **kwargs: Any) -> str:
        return self._run(*args, **kwargs)


class CorrelationTool(BaseTool):
    """Cross-service log correlation and causal chain analysis."""
    name: str = "correlation_tool"
    description: str = (
        "Analyse cross-service error propagation, detect causal chains, "
        "and identify anomaly windows. Use this to understand how one service failure "
        "cascaded into others, or to see the overall system health."
    )
    args_schema: Type[BaseModel] = CorrelationInput

    correlator: Any = Field(exclude=True)
    session_id: str = Field(exclude=True)

    class Config:
        arbitrary_types_allowed = True

    def _run(self, dummy: str = "run") -> str:
        result = self.correlator.correlate(self.session_id)
        chains = result.get("causal_chains", [])
        anomalies = result.get("anomalies", [])
        health = result.get("service_health", {})

        lines = ["=== CORRELATION ANALYSIS ==="]

        # Service health
        lines.append("\n📊 Service Health:")
        for svc, stats in health.items():
            lines.append(
                f"  {svc}: {stats['total']} total | "
                f"{stats['errors']} errors | {stats['warnings']} warnings"
            )

        # Causal chains
        if chains:
            lines.append(f"\n🔗 Causal Chains ({len(chains)} detected):")
            for c in chains[:10]:
                lines.append(
                    f"  {c['from_service']} → {c['to_service']} "
                    f"(+{c['delay_sec']}s): {c['from_message'][:100]}"
                )
        else:
            lines.append("\n🔗 No clear causal chains detected.")

        # Anomalies
        if anomalies:
            lines.append(f"\n⚠️  Anomaly Windows ({len(anomalies)}):")
            for a in anomalies[:10]:
                lines.append(
                    f"  {a['window']} → {a['error_count']} errors "
                    f"({a['error_rate_pct']}%) [{a['severity']}]"
                )
        else:
            lines.append("\n✅ No anomaly windows detected.")

        return "\n".join(lines)

    async def _arun(self, *args: Any, **kwargs: Any) -> str:
        return self._run(*args, **kwargs)
