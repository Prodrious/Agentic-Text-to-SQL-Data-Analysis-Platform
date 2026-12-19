"""Provider-agnostic LLM client with LiteLLM and deterministic offline mock support."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass

from agentic_sql.config import Settings
from agentic_sql.llm.tiering import ModelTier, ModelTierRouter


@dataclass(frozen=True)
class LLMResponse:
    text: str
    model: str
    tier: ModelTier
    input_tokens: int
    output_tokens: int
    cost_usd: float
    latency_ms: float


def _approx_tokens(text: str) -> int:
    return max(1, len(text) // 4)


def _strip_sql_fences(raw: str) -> str:
    cleaned = raw.strip()
    match = re.search(r"```(?:sql)?\s*(.*?)```", cleaned, flags=re.IGNORECASE | re.DOTALL)
    if match:
        return match.group(1).strip()
    return cleaned


class LLMClient:
    """Unified LLM wrapper supporting LiteLLM (OpenAI/Gemini/Anthropic) and offline mock mode."""

    def __init__(self, settings: Settings, tier_router: ModelTierRouter | None = None) -> None:
        self.settings = settings
        self.tier_router = tier_router or ModelTierRouter(settings)

    def generate_sql(
        self,
        *,
        question: str,
        schema_context: str,
        tier: ModelTier,
        model_name: str,
        previous_sql: str | None = None,
        error_feedback: str | None = None,
    ) -> LLMResponse:
        system_prompt = (
            "You are an expert DuckDB SQL engineer. Generate a single valid DuckDB SELECT query "
            "using ONLY the provided tables and columns. Never emit DDL/DML. Return SQL only."
        )
        user_prompt = f"Schema Context:\n{schema_context}\n\nQuestion: {question}\n"
        if error_feedback and previous_sql:
            user_prompt += (
                f"\nPrevious SQL failed:\n{previous_sql}\n"
                f"Error: {error_feedback}\n"
                "Fix the SQL query and ensure all table and column names exist in the schema."
            )

        if self.settings.llm_provider.lower() in {"litellm", "groq"}:
            return self._call_litellm(system_prompt, user_prompt, tier, model_name, strip_fences=True)
        return self._mock_sql(question, schema_context, tier, model_name, user_prompt)

    def summarize_results(
        self,
        *,
        question: str,
        sql: str,
        columns: list[str],
        rows: list[dict],
        tier: ModelTier = "fast",
    ) -> LLMResponse:
        model_name = self.settings.fast_model if tier == "fast" else self.settings.strong_model
        system_prompt = "You are a senior data analyst. Summarize the SQL query results concisely in 2-3 sentences."
        preview_rows = rows[:15]
        user_prompt = f"Question: {question}\nSQL: {sql}\nColumns: {columns}\nRows (up to 15): {preview_rows}"

        if self.settings.llm_provider.lower() in {"litellm", "groq"}:
            return self._call_litellm(system_prompt, user_prompt, tier, model_name, strip_fences=False)
        return self._mock_summary(question, columns, rows, tier, model_name, user_prompt)

    def summarize_deterministic(
        self,
        *,
        question: str,
        columns: list[str],
        rows: list[dict],
        tier: ModelTier = "fast",
    ) -> LLMResponse:
        """Zero-cost, sub-millisecond deterministic result summary without an LLM call."""
        resp = self._mock_summary(question, columns, rows, tier, "deterministic", "")
        return LLMResponse(
            text=resp.text,
            model="deterministic",
            tier=tier,
            input_tokens=0,
            output_tokens=0,
            cost_usd=0.0,
            latency_ms=resp.latency_ms,
        )

    def _resolve_api_key(self, model_name: str) -> str | None:
        low = model_name.lower()
        if low.startswith("groq/"):
            return self.settings.groq_api_key
        if low.startswith("gemini/"):
            return self.settings.gemini_api_key
        if low.startswith("anthropic/"):
            return self.settings.anthropic_api_key
        return self.settings.openai_api_key

    def _call_litellm(
        self,
        system_prompt: str,
        user_prompt: str,
        tier: ModelTier,
        model_name: str,
        *,
        strip_fences: bool,
    ) -> LLMResponse:
        import litellm  # lazy import so offline tests stay fast

        resolved_model = (
            f"groq/{model_name}"
            if self.settings.llm_provider.lower() == "groq" and not model_name.startswith("groq/")
            else model_name
        )
        api_key = self._resolve_api_key(resolved_model)
        kwargs: dict[str, object] = {
            "model": resolved_model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": self.settings.llm_temperature,
        }
        if api_key:
            kwargs["api_key"] = api_key

        start = time.perf_counter()
        resp = litellm.completion(**kwargs)
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        content = resp.choices[0].message.content or ""
        if strip_fences:
            content = _strip_sql_fences(content)

        usage = getattr(resp, "usage", None)
        in_tok = int(getattr(usage, "prompt_tokens", 0) or _approx_tokens(system_prompt + user_prompt))
        out_tok = int(getattr(usage, "completion_tokens", 0) or _approx_tokens(content))
        cost = self.tier_router.estimate_cost_usd(tier, in_tok, out_tok)
        return LLMResponse(
            text=content,
            model=resolved_model,
            tier=tier,
            input_tokens=in_tok,
            output_tokens=out_tok,
            cost_usd=cost,
            latency_ms=round(elapsed_ms, 2),
        )

    def _mock_sql(
        self,
        question: str,
        schema_context: str,
        tier: ModelTier,
        model_name: str,
        user_prompt: str,
    ) -> LLMResponse:
        start = time.perf_counter()
        q = question.lower()
        sql = self._rule_based_sql(q, schema_context)
        in_tok = _approx_tokens(user_prompt)
        out_tok = _approx_tokens(sql)
        cost = self.tier_router.estimate_cost_usd(tier, in_tok, out_tok)
        elapsed_ms = (time.perf_counter() - start) * 1000.0 + 12.0
        return LLMResponse(
            text=sql,
            model=f"{model_name} (mock)",
            tier=tier,
            input_tokens=in_tok,
            output_tokens=out_tok,
            cost_usd=cost,
            latency_ms=round(elapsed_ms, 2),
        )

    @staticmethod
    def _rule_based_sql(q: str, schema_context: str) -> str:
        # 1. Subscriptions / MRR / ARR / Churn
        if "mrr" in q or "monthly recurring" in q or ("recurring revenue" in q and "plan" in q):
            return (
                "SELECT p.plan_name, COUNT(s.subscription_id) AS active_subscriptions, "
                "ROUND(SUM(s.mrr_amount), 2) AS total_mrr, ROUND(SUM(s.mrr_amount) * 12, 2) AS total_arr "
                "FROM subscriptions s JOIN plans p ON s.plan_id = p.plan_id "
                "WHERE s.status = 'active' GROUP BY p.plan_name ORDER BY total_mrr DESC LIMIT 20"
            )
        if "churn" in q:
            return (
                "SELECT p.plan_name, COUNT(*) AS total_subs, "
                "SUM(CASE WHEN s.status = 'cancelled' THEN 1 ELSE 0 END) AS cancelled_subs, "
                "ROUND(100.0 * SUM(CASE WHEN s.status = 'cancelled' THEN 1 ELSE 0 END) / COUNT(*), 2) AS churn_rate_pct "
                "FROM subscriptions s JOIN plans p ON s.plan_id = p.plan_id "
                "GROUP BY p.plan_name ORDER BY churn_rate_pct DESC LIMIT 20"
            )
        # 2. Top products by revenue / margin
        if ("product" in q or "sku" in q) and ("revenue" in q or "sales" in q or "top" in q):
            return (
                "SELECT p.product_name, c.category_name, SUM(oi.quantity) AS units_sold, "
                "ROUND(SUM(oi.line_total), 2) AS total_revenue "
                "FROM order_items oi "
                "JOIN orders o ON oi.order_id = o.order_id "
                "JOIN products p ON oi.product_id = p.product_id "
                "JOIN categories c ON p.category_id = c.category_id "
                "WHERE o.status NOT IN ('cancelled', 'refunded') "
                "GROUP BY p.product_name, c.category_name "
                "ORDER BY total_revenue DESC LIMIT 10"
            )
        if "margin" in q:
            return (
                "SELECT c.category_name, COUNT(p.product_id) AS sku_count, "
                "ROUND(AVG((p.list_price - p.unit_cost) / NULLIF(p.list_price, 0)) * 100.0, 2) AS avg_gross_margin_pct "
                "FROM products p JOIN categories c ON p.category_id = c.category_id "
                "GROUP BY c.category_name ORDER BY avg_gross_margin_pct DESC LIMIT 20"
            )
        # 3. Monthly revenue / order trend / AOV / GMV
        if ("monthly" in q or "trend" in q or "month" in q) and ("revenue" in q or "orders" in q or "gmv" in q):
            return (
                "SELECT STRFTIME(ordered_at, '%Y-%m') AS order_month, COUNT(*) AS order_count, "
                "ROUND(SUM(gross_amount), 2) AS gmv, ROUND(SUM(net_amount), 2) AS net_revenue, "
                "ROUND(AVG(net_amount), 2) AS aov "
                "FROM orders WHERE status NOT IN ('cancelled', 'refunded') "
                "GROUP BY order_month ORDER BY order_month ASC LIMIT 24"
            )
        if "region" in q and ("revenue" in q or "orders" in q or "sales" in q):
            return (
                "SELECT a.region, COUNT(o.order_id) AS order_count, "
                "ROUND(SUM(o.net_amount), 2) AS net_revenue "
                "FROM orders o JOIN accounts a ON o.account_id = a.account_id "
                "WHERE o.status NOT IN ('cancelled', 'refunded') "
                "GROUP BY a.region ORDER BY net_revenue DESC LIMIT 20"
            )
        # 4. Marketing ROAS / CAC / ad spend
        if "roas" in q or "campaign" in q or "ad spend" in q or "marketing" in q:
            return (
                "SELECT c.campaign_name, c.channel, ROUND(SUM(s.spend_amount), 2) AS total_spend, "
                "SUM(s.clicks) AS total_clicks, SUM(s.impressions) AS total_impressions "
                "FROM campaigns c JOIN ad_spend_daily s ON c.campaign_id = s.campaign_id "
                "GROUP BY c.campaign_name, c.channel ORDER BY total_spend DESC LIMIT 15"
            )
        # 5. Support SLA & CSAT
        if "sla" in q or "ticket" in q or "csat" in q or "support" in q:
            return (
                "SELECT t.priority, COUNT(t.ticket_id) AS ticket_count, "
                "ROUND(100.0 * SUM(CASE WHEN t.sla_breached THEN 1 ELSE 0 END) / COUNT(*), 2) AS sla_breach_pct, "
                "ROUND(AVG(cs.rating), 2) AS avg_csat "
                "FROM tickets t LEFT JOIN csat_surveys cs ON t.ticket_id = cs.ticket_id "
                "GROUP BY t.priority ORDER BY ticket_count DESC LIMIT 20"
            )
        # 6. Sales pipeline / opportunities
        if "pipeline" in q or "opportunit" in q or "deal" in q or "acv" in q:
            return (
                "SELECT ps.stage_name, COUNT(o.opportunity_id) AS deal_count, "
                "ROUND(SUM(o.amount), 2) AS total_acv, ROUND(AVG(o.amount), 2) AS avg_deal_size "
                "FROM opportunities o JOIN pipeline_stages ps ON o.stage_id = ps.stage_id "
                "GROUP BY ps.stage_name, ps.stage_order ORDER BY ps.stage_order ASC LIMIT 20"
            )
        # 7. Finance expenses / budget
        if "expense" in q or "budget" in q or "cost center" in q or "opex" in q or "vendor" in q:
            return (
                "SELECT cc.name AS cost_center, COUNT(e.expense_id) AS expense_count, "
                "ROUND(SUM(e.amount), 2) AS total_opex "
                "FROM expenses e JOIN cost_centers cc ON e.cost_center_id = cc.cost_center_id "
                "WHERE e.approved = TRUE GROUP BY cc.name ORDER BY total_opex DESC LIMIT 20"
            )
        # 8. HR headcount / department / payroll
        if "headcount" in q or "employee" in q or "department" in q:
            return (
                "SELECT d.department_name, COUNT(e.employee_id) AS headcount, "
                "ROUND(AVG(o.progress_pct), 1) AS avg_okr_progress "
                "FROM employees e JOIN departments d ON e.department_id = d.department_id "
                "LEFT JOIN okrs o ON d.department_id = o.department_id "
                "WHERE e.employment_status = 'active' "
                "GROUP BY d.department_name ORDER BY headcount DESC LIMIT 20"
            )
        # 9. Customer contact / PII masking demo query
        if ("customer" in q or "user" in q) and ("email" in q or "phone" in q):
            return (
                "SELECT u.user_id, u.full_name, u.email, u.phone, u.country, "
                "COUNT(o.order_id) AS order_count, ROUND(COALESCE(SUM(o.net_amount), 0), 2) AS lifetime_spend "
                "FROM users u LEFT JOIN orders o ON u.user_id = o.user_id "
                "GROUP BY u.user_id, u.full_name, u.email, u.phone, u.country "
                "ORDER BY lifetime_spend DESC LIMIT 15"
            )
        # 10. Warehouse inventory
        if "inventory" in q or "warehouse" in q or "stock" in q:
            return (
                "SELECT w.warehouse_code, w.region, SUM(il.on_hand_qty) AS total_on_hand, "
                "SUM(il.reserved_qty) AS total_reserved "
                "FROM inventory_levels il JOIN warehouses w ON il.warehouse_id = w.warehouse_id "
                "GROUP BY w.warehouse_code, w.region ORDER BY total_on_hand DESC LIMIT 20"
            )

        # Fallback: inspect first retrieved table in schema_context
        table_match = re.search(r"TABLE\s+([a-z_]+)\s+\(", schema_context)
        tbl = table_match.group(1) if table_match else "orders"
        return f"SELECT COUNT(*) AS row_count FROM {tbl} LIMIT 10"

    def _mock_summary(
        self,
        question: str,
        columns: list[str],
        rows: list[dict],
        tier: ModelTier,
        model_name: str,
        user_prompt: str,
    ) -> LLMResponse:
        start = time.perf_counter()
        if not rows:
            summary = f"No matching records were found for '{question}'."
        else:
            top = rows[0]
            highlights = ", ".join(f"{k}={v}" for k, v in list(top.items())[:4])
            summary = (
                f"Returned {len(rows)} row(s) across {len(columns)} column(s) for '{question}'. "
                f"Leading record: {highlights}."
            )
        in_tok = _approx_tokens(user_prompt)
        out_tok = _approx_tokens(summary)
        cost = self.tier_router.estimate_cost_usd(tier, in_tok, out_tok)
        elapsed_ms = (time.perf_counter() - start) * 1000.0 + 4.0
        return LLMResponse(
            text=summary,
            model=f"{model_name} (mock)",
            tier=tier,
            input_tokens=in_tok,
            output_tokens=out_tok,
            cost_usd=cost,
            latency_ms=round(elapsed_ms, 2),
        )
