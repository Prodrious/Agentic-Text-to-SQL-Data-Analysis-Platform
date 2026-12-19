"""Data Analyst & Chart Synthesizer agent."""

from __future__ import annotations

from typing import Any

from agentic_sql.agents.models import ChartSpec
from agentic_sql.llm.client import LLMClient, LLMResponse
from agentic_sql.llm.tiering import ModelTier


class AnalystAgent:
    """Synthesizes natural-language insights and picks the optimal chart representation."""

    def __init__(self, llm_client: LLMClient) -> None:
        self.llm_client = llm_client

    def recommend_chart(
        self,
        question: str,
        intent: str,
        columns: list[str],
        rows: list[dict[str, Any]],
    ) -> ChartSpec:
        if not rows or not columns:
            return ChartSpec(chart_type="table", title=question)

        if len(rows) == 1 and len(columns) <= 3:
            return ChartSpec(chart_type="kpi", title=question, y_keys=columns)

        sample = rows[0]
        numeric_cols = [
            c for c in columns
            if isinstance(sample.get(c), (int, float)) and not isinstance(sample.get(c), bool)
            and not c.endswith("_id")
        ]
        categorical_cols = [
            c for c in columns
            if isinstance(sample.get(c), str)
        ]

        if not numeric_cols or not categorical_cols:
            return ChartSpec(chart_type="table", title=question)

        x_key = categorical_cols[0]
        y_keys = numeric_cols[:3]

        if intent == "time_series_trend" or any(t in x_key.lower() for t in ("month", "date", "week", "quarter", "period")):
            return ChartSpec(chart_type="line", title=question, x_key=x_key, y_keys=y_keys)

        if len(rows) <= 6 and len(y_keys) == 1 and any(k in question.lower() for k in ("share", "distribution", "split", "mix")):
            return ChartSpec(chart_type="pie", title=question, x_key=x_key, y_keys=y_keys)

        return ChartSpec(chart_type="bar", title=question, x_key=x_key, y_keys=y_keys)

    def analyze(
        self,
        *,
        question: str,
        intent: str,
        sql: str,
        columns: list[str],
        rows: list[dict[str, Any]],
        tier: ModelTier = "fast",
        mode: str = "auto",
    ) -> tuple[str, ChartSpec, LLMResponse]:
        chart = self.recommend_chart(question, intent, columns, rows)
        resolved_mode = mode.lower().strip()
        use_deterministic = (
            resolved_mode == "deterministic"
            or (resolved_mode == "auto" and tier == "fast")
        )
        if use_deterministic:
            resp = self.llm_client.summarize_deterministic(
                question=question,
                columns=columns,
                rows=rows,
                tier=tier,
            )
            return resp.text, chart, resp

        llm_resp = self.llm_client.summarize_results(
            question=question,
            sql=sql,
            columns=columns,
            rows=rows,
            tier=tier,
        )
        return llm_resp.text, chart, llm_resp
