"""Semantic layer defining canonical metrics, synonyms, formulas, and default filters."""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass(frozen=True)
class SemanticMetric:
    """Canonical business metric definition used for grounding Text-to-SQL."""

    name: str
    display_name: str
    description: str
    sql_expression: str
    tables: tuple[str, ...]
    default_filter: str | None = None
    synonyms: tuple[str, ...] = field(default_factory=tuple)
    unit: str = "USD"

    def to_prompt_block(self) -> str:
        filt = f" | default_filter: {self.default_filter}" if self.default_filter else ""
        return (
            f"- {self.name} ({self.display_name}, {self.unit}): {self.description} "
            f"| SQL: {self.sql_expression} | tables: {', '.join(self.tables)}{filt}"
        )


SEMANTIC_METRICS: tuple[SemanticMetric, ...] = (
    SemanticMetric(
        name="mrr",
        display_name="Monthly Recurring Revenue",
        description="Sum of active subscription MRR",
        sql_expression="SUM(subscriptions.mrr_amount)",
        tables=("subscriptions", "plans", "accounts"),
        default_filter="subscriptions.status = 'active'",
        synonyms=("monthly recurring revenue", "recurring revenue", "mrr"),
    ),
    SemanticMetric(
        name="arr",
        display_name="Annual Recurring Revenue",
        description="Annualized recurring revenue (12 * active MRR)",
        sql_expression="SUM(subscriptions.mrr_amount) * 12",
        tables=("subscriptions", "plans", "accounts"),
        default_filter="subscriptions.status = 'active'",
        synonyms=("annual recurring revenue", "arr"),
    ),
    SemanticMetric(
        name="gmv",
        display_name="Gross Merchandise Value",
        description="Total gross order value excluding cancelled orders",
        sql_expression="SUM(orders.gross_amount)",
        tables=("orders",),
        default_filter="orders.status != 'cancelled'",
        synonyms=("gross merchandise value", "gross sales", "gmv"),
    ),
    SemanticMetric(
        name="net_revenue",
        display_name="Net Order Revenue",
        description="Total net order amount excluding cancelled and refunded orders",
        sql_expression="SUM(orders.net_amount)",
        tables=("orders", "order_items", "products"),
        default_filter="orders.status NOT IN ('cancelled', 'refunded')",
        synonyms=("net revenue", "revenue", "sales revenue", "net sales"),
    ),
    SemanticMetric(
        name="aov",
        display_name="Average Order Value",
        description="Average net order value across valid orders",
        sql_expression="AVG(orders.net_amount)",
        tables=("orders",),
        default_filter="orders.status != 'cancelled'",
        synonyms=("average order value", "aov", "avg order size"),
    ),
    SemanticMetric(
        name="churn_rate",
        display_name="Subscription Churn Rate",
        description="Percentage of cancelled subscriptions over total subscriptions",
        sql_expression="ROUND(100.0 * SUM(CASE WHEN subscriptions.status = 'cancelled' THEN 1 ELSE 0 END) / COUNT(*), 2)",
        tables=("subscriptions",),
        synonyms=("churn", "churn rate", "cancellation rate"),
        unit="%",
    ),
    SemanticMetric(
        name="roas",
        display_name="Return on Ad Spend",
        description="Attributed order revenue divided by ad spend",
        sql_expression="SUM(orders.net_amount * attribution_touches.touch_weight) / NULLIF(SUM(ad_spend_daily.spend_amount), 0)",
        tables=("campaigns", "ad_spend_daily", "attribution_touches", "orders"),
        synonyms=("roas", "return on ad spend", "ad efficiency", "campaign roi"),
        unit="ratio",
    ),
    SemanticMetric(
        name="cac",
        display_name="Customer Acquisition Cost",
        description="Total ad spend divided by converted orders/users",
        sql_expression="SUM(ad_spend_daily.spend_amount) / NULLIF(COUNT(DISTINCT attribution_touches.user_id), 0)",
        tables=("ad_spend_daily", "attribution_touches", "campaigns"),
        synonyms=("cac", "customer acquisition cost", "acquisition cost"),
    ),
    SemanticMetric(
        name="sla_breach_rate",
        display_name="Support SLA Breach Rate",
        description="Percentage of support tickets that breached SLA target",
        sql_expression="ROUND(100.0 * SUM(CASE WHEN tickets.sla_breached THEN 1 ELSE 0 END) / COUNT(*), 2)",
        tables=("tickets", "sla_policies"),
        synonyms=("sla breach", "sla breach rate", "missed sla", "ticket sla"),
        unit="%",
    ),
    SemanticMetric(
        name="avg_csat",
        display_name="Average CSAT Score",
        description="Mean post-ticket customer satisfaction rating (1-5)",
        sql_expression="ROUND(AVG(csat_surveys.rating), 2)",
        tables=("csat_surveys", "tickets"),
        synonyms=("csat", "customer satisfaction", "satisfaction score"),
        unit="score",
    ),
    SemanticMetric(
        name="pipeline_acv",
        display_name="Sales Pipeline Value",
        description="Sum of opportunity deal amounts",
        sql_expression="SUM(opportunities.amount)",
        tables=("opportunities", "pipeline_stages", "accounts"),
        synonyms=("pipeline", "pipeline value", "acv", "deals", "opportunities"),
    ),
    SemanticMetric(
        name="operating_expenses",
        display_name="Operating Expenses",
        description="Approved operating expenses by vendor or cost center",
        sql_expression="SUM(expenses.amount)",
        tables=("expenses", "cost_centers", "vendors"),
        default_filter="expenses.approved = TRUE",
        synonyms=("opex", "operating expenses", "expenses", "spend", "burn"),
    ),
    SemanticMetric(
        name="headcount",
        display_name="Active Employee Headcount",
        description="Count of active employees",
        sql_expression="COUNT(employees.employee_id)",
        tables=("employees", "departments", "locations"),
        default_filter="employees.employment_status = 'active'",
        synonyms=("headcount", "employee count", "staff", "employees"),
        unit="count",
    ),
    SemanticMetric(
        name="gross_margin_pct",
        display_name="Catalog Gross Margin %",
        description="Average product gross margin percentage",
        sql_expression="ROUND(100.0 * AVG((products.list_price - products.unit_cost) / NULLIF(products.list_price, 0)), 2)",
        tables=("products", "categories", "brands"),
        synonyms=("gross margin", "margin", "profit margin"),
        unit="%",
    ),
)


_STOPWORDS: frozenset[str] = frozenset({
    "the", "and", "or", "of", "to", "in", "by", "for", "with", "on", "a", "an",
    "is", "are", "was", "were", "what", "how", "show", "get", "list", "total",
    "per", "from", "over", "across", "average", "sum", "count", "that", "this",
})


class SemanticLayer:
    """Matches natural-language questions against canonical business metrics."""

    def __init__(self, metrics: tuple[SemanticMetric, ...] = SEMANTIC_METRICS) -> None:
        self.metrics = metrics

    def match_metrics(self, query: str, top_k: int = 4) -> list[SemanticMetric]:
        q_lower = query.lower()
        q_tokens = set(re.findall(r"[a-z0-9_]+", q_lower)) - _STOPWORDS
        scored: list[tuple[float, SemanticMetric]] = []

        for metric in self.metrics:
            score = 0.0
            for syn in metric.synonyms:
                if re.search(rf"\b{re.escape(syn)}\b", q_lower):
                    score += 3.0 + len(syn.split()) * 0.5
            desc_tokens = set(re.findall(r"[a-z0-9_]+", metric.description.lower())) - _STOPWORDS
            overlap = len(q_tokens & desc_tokens)
            if overlap >= 2:
                score += overlap * 0.6
            if metric.name in q_tokens:
                score += 2.5
            if score >= 1.2:
                scored.append((score, metric))

        scored.sort(key=lambda item: item[0], reverse=True)
        return [m for _, m in scored[:top_k]]

    def list_all(self) -> list[SemanticMetric]:
        return list(self.metrics)
