"""Tests for Hybrid Schema RAG, FK Join Graph, and Semantic Layer."""

from __future__ import annotations

from agentic_sql.rag.join_graph import JoinGraph
from agentic_sql.rag.schema_retriever import SchemaRetriever
from agentic_sql.semantic.layer import SemanticLayer


def test_semantic_layer_matches_canonical_metrics() -> None:
    layer = SemanticLayer()
    mrr_hits = layer.match_metrics("What is our monthly recurring revenue and ARR by plan?")
    names = {m.name for m in mrr_hits}
    assert "mrr" in names
    assert "arr" in names

    sla_hits = layer.match_metrics("Show support ticket SLA breach rate and CSAT")
    assert any(m.name == "sla_breach_rate" for m in sla_hits)

    # Stopwords like "and" must not falsely trigger unrelated metrics like net_revenue
    hr_hits = layer.match_metrics("employee compensation and attrition")
    assert "net_revenue" not in {m.name for m in hr_hits}


def test_fk_join_graph_finds_bridge_tables() -> None:
    graph = JoinGraph()
    path = graph.shortest_path("orders", "products")
    assert path is not None
    tables_in_path = {e.left_table for e in path} | {e.right_table for e in path}
    assert "order_items" in tables_in_path

    expanded, edges = graph.expand_tables_with_bridges(["orders", "products"])
    assert "order_items" in expanded
    assert any(e.left_table == "order_items" or e.right_table == "order_items" for e in edges)


def test_schema_rag_retrieves_domain_tables() -> None:
    retriever = SchemaRetriever()

    res_billing = retriever.retrieve("Active subscription MRR and churn rate by plan tier")
    tbls_billing = {t.name for t in res_billing.tables}
    assert "subscriptions" in tbls_billing
    assert "plans" in tbls_billing

    res_hr = retriever.retrieve("Employee headcount and OKR progress by department")
    tbls_hr = {t.name for t in res_hr.tables}
    assert "employees" in tbls_hr
    assert "departments" in tbls_hr

    res_fin = retriever.retrieve("Approved operating expenses by cost center and vendor")
    tbls_fin = {t.name for t in res_fin.tables}
    assert "expenses" in tbls_fin
    assert "cost_centers" in tbls_fin
