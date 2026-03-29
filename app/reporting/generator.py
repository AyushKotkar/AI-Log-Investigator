"""
Report generator — produces a structured text report from agent output.
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.utils.models import RCAReport, QueryResult
from app.correlation.engine import CorrelationEngine
from app.embeddings.mongo_store import MongoStore
from app.utils.logger import get_logger

logger = get_logger("reporting.generator")

REPORT_TEMPLATE = """\
╔══════════════════════════════════════════════════════════════════╗
║          AI ROOT CAUSE ANALYSIS REPORT                          ║
╚══════════════════════════════════════════════════════════════════╝

Session ID   : {session_id}
Generated At : {generated_at}
Query        : {query}
Confidence   : {confidence:.1f}%
Response Time: {response_time_ms:.0f} ms

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  ROOT CAUSE
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{root_cause}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  FULL ANALYSIS
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{full_answer}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  AFFECTED SERVICES
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{affected_services}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  CAUSAL CHAINS (Cross-Service Propagation)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{causal_chains}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  ANOMALY WINDOWS
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{anomalies}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  RETRIEVED EVIDENCE SOURCES
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{sources}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  SYSTEM METRICS
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{metrics}

══════════════════════════════════════════════════════════════════
  END OF REPORT
══════════════════════════════════════════════════════════════════
"""


class ReportGenerator:
    def __init__(
        self,
        mongo: MongoStore,
        correlator: CorrelationEngine,
        output_dir: str = "output",
    ) -> None:
        self.mongo = mongo
        self.correlator = correlator
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def generate(self, result: QueryResult, metrics: Optional[Dict] = None) -> str:
        """Generate and save a report. Returns the file path."""
        session_id = result.session_id

        # Run correlation for report enrichment
        try:
            corr = self.correlator.correlate(session_id)
        except Exception as e:
            logger.warning(f"Correlation failed for report: {e}")
            corr = {}

        chains = corr.get("causal_chains", [])
        anomalies = corr.get("anomalies", [])
        health = corr.get("service_health", {})

        # Extract root cause from answer
        root_cause = self._extract_section(result.answer, "ROOT CAUSE")
        if not root_cause:
            root_cause = result.answer[:500]

        # Format sections
        chains_text = self._format_chains(chains)
        anomalies_text = self._format_anomalies(anomalies)
        services_text = self._format_services(health)
        sources_text = self._format_sources(result.sources)
        metrics_text = json.dumps(metrics or {}, indent=2)

        report_text = REPORT_TEMPLATE.format(
            session_id=session_id,
            generated_at=datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S UTC"),
            query=result.query,
            confidence=result.confidence,
            response_time_ms=result.response_time_ms,
            root_cause=root_cause,
            full_answer=result.answer,
            affected_services=services_text,
            causal_chains=chains_text,
            anomalies=anomalies_text,
            sources=sources_text,
            metrics=metrics_text,
        )

        # Save file
        ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        filename = self.output_dir / f"report_{ts}.txt"
        filename.write_text(report_text, encoding="utf-8")
        logger.info(f"Report saved: {filename}")
        return str(filename)

    def _extract_section(self, text: str, section: str) -> str:
        pattern = rf"{re.escape(section)}[:\s*]+(.+?)(?=\n[A-Z]{{3,}}[:\s*]|\Z)"
        m = re.search(pattern, text, re.S | re.I)
        if m:
            return m.group(1).strip()[:1000]
        return ""

    def _format_chains(self, chains: List[Dict]) -> str:
        if not chains:
            return "  No causal chains detected."
        lines = []
        for c in chains[:10]:
            lines.append(
                f"  ▶ {c['from_service']} → {c['to_service']} (+{c['delay_sec']}s)\n"
                f"    Trigger: {c['from_message'][:120]}\n"
                f"    Effect : {c['to_message'][:120]}"
            )
        return "\n\n".join(lines)

    def _format_anomalies(self, anomalies: List[Dict]) -> str:
        if not anomalies:
            return "  No anomaly windows detected."
        lines = []
        for a in anomalies:
            lines.append(
                f"  [{a['severity']}] {a['window']} — "
                f"{a['error_count']} errors / {a['total_count']} total "
                f"({a['error_rate_pct']}%)"
            )
        return "\n".join(lines)

    def _format_services(self, health: Dict) -> str:
        if not health:
            return "  No service data available."
        lines = []
        for svc, stats in sorted(health.items(), key=lambda x: -x[1].get("errors", 0)):
            bar = "🔴" if stats.get("errors", 0) > 0 else "🟢"
            lines.append(
                f"  {bar} {svc:30s} | total={stats['total']:5d} | "
                f"errors={stats.get('errors',0):4d} | warnings={stats.get('warnings',0):4d}"
            )
        return "\n".join(lines)

    def _format_sources(self, sources: List[Dict]) -> str:
        if not sources:
            return "  No sources tracked (check verbose logs)."
        lines = []
        for i, s in enumerate(sources[:10], 1):
            lines.append(f"  [{i}] {s.get('excerpt', str(s))[:200]}")
        return "\n".join(lines)
