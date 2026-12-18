"""Complexity-based model tiering and token cost estimation."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from agentic_sql.config import Settings

ModelTier = Literal["fast", "strong"]


@dataclass(frozen=True)
class TierSelection:
    tier: ModelTier
    model_name: str
    reason: str
    complexity_score: int


class ModelTierRouter:
    """Routes queries between fast/cheap and strong/frontier models, escalating on retries."""

    _COMPLEX_KEYWORDS = (
        "cohort",
        "retention",
        "churn",
        "roas",
        "cac",
        "attribution",
        "month-over-month",
        "mom",
        "yoy",
        "running total",
        "cumulative",
        "percentile",
        "rank",
        "window",
        "compare",
        "versus",
        "vs",
        "correlation",
        "funnel",
        "ltv",
        "margin",
    )

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def select_tier(
        self,
        question: str,
        *,
        num_candidate_tables: int,
        matched_metric_count: int,
        attempt: int = 1,
    ) -> TierSelection:
        # Escalate to strong tier on retry >= 2
        if attempt >= 2:
            return TierSelection(
                tier="strong",
                model_name=self.settings.strong_model,
                reason=f"Escalated to strong tier on self-correction retry #{attempt}",
                complexity_score=10,
            )

        q_lower = question.lower()
        score = 0
        if num_candidate_tables >= 11:
            score += 1
        if matched_metric_count >= 3:
            score += 1
        if len(question.split()) > 16:
            score += 1
        for kw in self._COMPLEX_KEYWORDS:
            if re.search(rf"\b{re.escape(kw)}\b", q_lower):
                score += 2

        if score >= 4:
            return TierSelection(
                tier="strong",
                model_name=self.settings.strong_model,
                reason=f"Complex analytical query (score={score})",
                complexity_score=score,
            )
        return TierSelection(
            tier="fast",
            model_name=self.settings.fast_model,
            reason=f"Standard query routed to fast tier (score={score})",
            complexity_score=score,
        )

    def estimate_cost_usd(self, tier: ModelTier, input_tokens: int, output_tokens: int) -> float:
        if tier == "strong":
            in_rate = self.settings.strong_input_cost_per_1m
            out_rate = self.settings.strong_output_cost_per_1m
        else:
            in_rate = self.settings.fast_input_cost_per_1m
            out_rate = self.settings.fast_output_cost_per_1m
        cost = (input_tokens / 1_000_000.0) * in_rate + (output_tokens / 1_000_000.0) * out_rate
        return round(cost, 6)
