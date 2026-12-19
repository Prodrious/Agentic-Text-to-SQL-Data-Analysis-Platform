"""Tests for Groq provider configuration, model normalization, and LiteLLM routing."""

from __future__ import annotations

from types import SimpleNamespace

import litellm

from agentic_sql.config import Settings
from agentic_sql.llm.client import LLMClient


def test_groq_settings_defaults_and_prefixing(monkeypatch) -> None:
    for var in ("FAST_MODEL", "STRONG_MODEL", "LLM_PROVIDER", "GROQ_API_KEY"):
        monkeypatch.delenv(var, raising=False)

    cfg = Settings(_env_file=None, llm_provider="groq", groq_api_key="gsk_test_123")
    assert cfg.fast_model == "groq/llama-3.1-8b-instant"
    assert cfg.strong_model == "groq/llama-3.3-70b-versatile"
    assert cfg.fast_input_cost_per_1m == 0.05
    assert cfg.strong_output_cost_per_1m == 0.79

    custom = Settings(
        _env_file=None,
        llm_provider="groq",
        fast_model="llama-3.1-8b-instant",
        strong_model="qwen/qwen3-32b",
    )
    assert custom.fast_model == "groq/llama-3.1-8b-instant"
    assert custom.strong_model == "groq/qwen/qwen3-32b"


def test_groq_client_calls_litellm_with_api_key_and_strips_fences(monkeypatch) -> None:
    for var in ("FAST_MODEL", "STRONG_MODEL", "LLM_PROVIDER", "GROQ_API_KEY"):
        monkeypatch.delenv(var, raising=False)

    captured: dict[str, object] = {}

    def _fake_completion(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content="```sql\nSELECT COUNT(*) AS cnt FROM orders LIMIT 10\n```")
                )
            ],
            usage=SimpleNamespace(prompt_tokens=200, completion_tokens=25),
        )

    monkeypatch.setattr(litellm, "completion", _fake_completion)

    cfg = Settings(_env_file=None, llm_provider="groq", groq_api_key="gsk_unit_test_key")
    client = LLMClient(cfg)
    resp = client.generate_sql(
        question="Count orders",
        schema_context="TABLE orders ...",
        tier="fast",
        model_name=cfg.fast_model,
    )

    assert captured["model"] == "groq/llama-3.1-8b-instant"
    assert captured["api_key"] == "gsk_unit_test_key"
    assert resp.text == "SELECT COUNT(*) AS cnt FROM orders LIMIT 10"
    assert resp.model == "groq/llama-3.1-8b-instant"
    assert resp.input_tokens == 200
    assert resp.output_tokens == 25
    assert resp.cost_usd > 0
