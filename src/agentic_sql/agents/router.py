"""Intent & complexity router agent."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class IntentResult:
    intent: str
    rationale: str


class IntentRouterAgent:
    """Classifies analytical user intent to guide schema linking and visualization."""

    def classify(self, question: str) -> IntentResult:
        q = question.lower()
        if any(w in q for w in ("trend", "monthly", "weekly", "daily", "over time", "month", "quarter")):
            return IntentResult("time_series_trend", "Temporal keywords detected")
        if any(w in q for w in ("top ", "bottom ", "highest", "lowest", "best ", "worst ", "rank")):
            return IntentResult("ranking", "Ranking/Top-N keywords detected")
        if any(w in q for w in ("by ", "breakdown", "per ", "distribution", "split")):
            return IntentResult("dimensional_breakdown", "Dimensional grouping detected")
        if any(w in q for w in ("how many", "total ", "average", "avg ", "rate", "mrr", "arr", "gmv", "churn", "roas", "cac")):
            return IntentResult("kpi_aggregation", "Aggregate KPI metric requested")
        return IntentResult("exploratory_lookup", "General structured lookup")
