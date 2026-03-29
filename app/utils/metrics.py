"""Metrics collection for evaluation."""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Dict, List


@dataclass
class MetricStore:
    query_times: List[float] = field(default_factory=list)
    retrieval_counts: List[int] = field(default_factory=list)
    feedback_scores: List[int] = field(default_factory=list)  # 1=correct, 0=incorrect

    def record_query(self, duration_ms: float, retrieved_docs: int) -> None:
        self.query_times.append(duration_ms)
        self.retrieval_counts.append(retrieved_docs)

    def record_feedback(self, correct: bool) -> None:
        self.feedback_scores.append(1 if correct else 0)

    def summary(self) -> Dict:
        if not self.query_times:
            return {"message": "No metrics recorded yet."}

        accuracy = (
            sum(self.feedback_scores) / len(self.feedback_scores) * 100
            if self.feedback_scores
            else None
        )
        return {
            "total_queries": len(self.query_times),
            "avg_response_ms": round(sum(self.query_times) / len(self.query_times), 2),
            "min_response_ms": round(min(self.query_times), 2),
            "max_response_ms": round(max(self.query_times), 2),
            "avg_retrieved_docs": round(
                sum(self.retrieval_counts) / len(self.retrieval_counts), 2
            ),
            "retrieval_accuracy_pct": round(accuracy, 2) if accuracy is not None else "N/A",
            "feedback_responses": len(self.feedback_scores),
        }


# Global singleton
_metrics = MetricStore()


def get_metrics() -> MetricStore:
    return _metrics
