"""Central typed configuration for Agentic SQL platform."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables or defaults."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # LLM configuration
    llm_provider: str = Field(default="mock", description="'mock', 'groq', or 'litellm'")
    fast_model: str = Field(default="gpt-4o-mini")
    strong_model: str = Field(default="gpt-4o")
    embedding_model: str | None = Field(default=None)
    llm_temperature: float = Field(default=0.0)

    # Provider API keys (loaded from .env or environment)
    groq_api_key: str | None = Field(default=None)
    openai_api_key: str | None = Field(default=None)
    gemini_api_key: str | None = Field(default=None)
    anthropic_api_key: str | None = Field(default=None)

    # Warehouse & Cache
    duckdb_path: Path = Field(default=Path("data/warehouse.duckdb"))
    redis_url: str = Field(default="redis://localhost:6379/0")
    cache_ttl_seconds: int = Field(default=3600)
    schema_version: str = Field(default="v1.0.0-80tables")

    # Execution, Retry & Guardrail Limits
    max_query_rows: int = Field(default=1000)
    max_retries: int = Field(default=3)
    max_join_count: int = Field(default=8)
    max_ast_depth: int = Field(default=25)
    query_timeout_seconds: float = Field(default=10.0)
    rag_top_k_tables: int = Field(default=8)

    # Estimated token pricing (USD per 1M tokens)
    fast_input_cost_per_1m: float = Field(default=0.15)
    fast_output_cost_per_1m: float = Field(default=0.60)
    strong_input_cost_per_1m: float = Field(default=2.50)
    strong_output_cost_per_1m: float = Field(default=10.00)

    @model_validator(mode="after")
    def _configure_provider_defaults(self) -> "Settings":
        if self.llm_provider.lower() == "groq":
            if self.fast_model == "gpt-4o-mini":
                self.fast_model = "groq/llama-3.1-8b-instant"
            elif not self.fast_model.startswith("groq/"):
                self.fast_model = f"groq/{self.fast_model}"

            if self.strong_model == "gpt-4o":
                self.strong_model = "groq/llama-3.3-70b-versatile"
            elif not self.strong_model.startswith("groq/"):
                self.strong_model = f"groq/{self.strong_model}"

            if (
                self.fast_input_cost_per_1m == 0.15
                and self.fast_output_cost_per_1m == 0.60
                and self.strong_input_cost_per_1m == 2.50
                and self.strong_output_cost_per_1m == 10.00
            ):
                self.fast_input_cost_per_1m = 0.05
                self.fast_output_cost_per_1m = 0.08
                self.strong_input_cost_per_1m = 0.59
                self.strong_output_cost_per_1m = 0.79
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings singleton."""
    return Settings()
