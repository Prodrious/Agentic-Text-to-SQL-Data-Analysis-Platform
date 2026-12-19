# Agentic Text-to-SQL & Data Analysis Platform

Enterprise multi-agent Natural-Language-to-SQL and Data Analysis platform built on an **80-table DuckDB warehouse** across **8 business domains**, with hybrid Schema RAG, a canonical Semantic Layer, defense-in-depth SQL/PII guardrails, 3-retry self-correction, two-tier caching, and persistent query trace history.

---

## Architecture & Execution Flow

Every query runs through [`AgenticSqlPipeline.run()`](src/agentic_sql/agents/pipeline.py) and is persisted to [`TraceStore`](src/agentic_sql/agents/trace_store.py) (`data/query_traces.jsonl`):

| Stage | Component | Responsibility |
| :--- | :--- | :--- |
| 1. Input Guard | [`PromptGuard`](src/agentic_sql/security/prompt_guard.py) | NFKC + Cyrillic homoglyph normalization; blocks prompt injection, stacked/destructive SQL, and PII/secret exfiltration |
| 2. Query Cache | [`QueryCache`](src/agentic_sql/cache/redis_cache.py) | Tier-1 SHA-256 exact match + Tier-2 vector cosine similarity (`>= 0.90`) in Redis with thread-safe `fakeredis` fallback |
| 3. Intent Routing | [`IntentRouterAgent`](src/agentic_sql/agents/router.py) | Word-boundary classification (`time_series_trend`, `ranking`, `dimensional_breakdown`, `kpi_aggregation`, `exploratory_lookup`) |
| 4. Schema RAG | [`SchemaRetriever`](src/agentic_sql/rag/schema_retriever.py) | Matches canonical metrics in [`SemanticLayer`](src/agentic_sql/semantic/layer.py), fuses BM25 + dense cosine vectors (`fastembed` `BAAI/bge-small-en-v1.5`, LiteLLM, or hash fallback) via RRF, and expands FK join bridges via [`JoinGraph`](src/agentic_sql/rag/join_graph.py) |
| 5. SQL Generation | [`ModelTierRouter`](src/agentic_sql/llm/tiering.py) + [`LLMClient`](src/agentic_sql/llm/client.py) | Scores complexity (`fast` vs `strong`), auto-escalates to `strong` on retry `>= 2`, enforces timeouts and transport retries |
| 6. AST & PII Guard | [`SqlValidator`](src/agentic_sql/security/sql_validator.py) + [`PiiMasker`](src/agentic_sql/security/pii_masker.py) | `sqlglot` AST checks: single `SELECT` only, 80-table allowlist, `<= 8` joins, AST depth `<= 25`, `LIMIT 1000` clamping, `SELECT *` blocked on PII tables, CTE/`UNION` PII lineage, and obfuscation blocking |
| 7. Execution & Self-Correction | [`WarehouseExecutor`](src/agentic_sql/warehouse/db.py) + [`diagnostics`](src/agentic_sql/agents/diagnostics.py) | Read-only DuckDB `EXPLAIN` + execution (`10.0s` timeout); retries up to 3 times with schema column hints or 1x `DISTINCT` value hints on empty filtered aggregates |
| 8. Masking & Synthesis | [`PiiMasker`](src/agentic_sql/security/pii_masker.py) + [`AnalystAgent`](src/agentic_sql/agents/analyst.py) | Runtime row masking (`email`, `phone`, `ssn`, `ip`, `name`, `address`, `salary`, `secret`), chart selection (`kpi`, `line`, `pie`, `bar`, `table`), and insight synthesis with deterministic fallback |

---

## Data Warehouse & Semantic Layer

- **80 Interconnected Tables across 8 Domains** ([`schema_registry.py`](src/agentic_sql/warehouse/schema_registry.py)):
  Core & Identity, E-Commerce & Catalog, Orders & Fulfillment, Subscriptions & Billing, Marketing & Attribution, Support & CRM, Finance & Accounting, and HR & Operations.
- **14 Canonical Semantic Metrics** ([`layer.py`](src/agentic_sql/semantic/layer.py)):
  `mrr`, `arr`, `gmv`, `net_revenue`, `aov`, `churn_rate`, `roas`, `cac`, `sla_breach_rate`, `avg_csat`, `pipeline_acv`, `operating_expenses`, `headcount`, and `gross_margin_pct`—grounding prompts with exact SQL expressions, tables, and default filters.

---

## Repository Structure

```text
├── src/agentic_sql/
│   ├── agents/          # Pipeline orchestrator, intent router, analyst, diagnostics, trace store
│   ├── backend/         # FastAPI REST + SSE server and static frontend mount
│   ├── cache/           # Two-tier exact + semantic Redis/fakeredis cache
│   ├── llm/             # Complexity tiering and LiteLLM/Groq/mock client
│   ├── rag/             # Hybrid BM25 + dense vector schema retriever and FK join graph
│   ├── security/        # PromptGuard, sqlglot SqlValidator, and PiiMasker
│   ├── semantic/        # Canonical business metric definitions
│   ├── warehouse/       # 80-table schema registry, deterministic seeder, read-only DuckDB runner
│   ├── cli.py           # Typer + Rich CLI entrypoint (`agentic-sql`)
│   └── config.py        # Typed Pydantic settings loaded from `.env`
├── frontend/src/        # React + TypeScript + Vite UI (Workspace, Trace history, Schema catalog)
├── tests/               # Pytest unit and integration test suites
├── .env.example         # Environment configuration template
└── pyproject.toml       # Python packaging, dependencies, and Ruff/Pytest config
```

---

## Quickstart

### Prerequisites
- Python `>= 3.11`
- Node.js & npm (only needed to run the Vite dev server or rebuild `frontend/dist`)
- Redis is optional (automatically falls back to in-memory `fakeredis` if unavailable)

### 1. Install & Initialize
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"

# Seed the 80-table DuckDB warehouse and precompute schema embeddings
agentic-sql init-db
agentic-sql index-schema
```

### 2. Configure Environment (`.env`)
Copy `.env.example` to `.env` and choose an LLM provider:
- **Offline deterministic mode** (zero API keys required): set `LLM_PROVIDER=mock`
- **Groq** (default in `.env.example`):
  ```ini
  LLM_PROVIDER=groq
  GROQ_API_KEY=gsk_...
  FAST_MODEL=groq/llama-3.1-8b-instant
  STRONG_MODEL=groq/llama-3.3-70b-versatile
  ```
- **OpenAI / Gemini / Anthropic via LiteLLM**: set `LLM_PROVIDER=litellm`, `FAST_MODEL`/`STRONG_MODEL`, and the matching provider API key (`OPENAI_API_KEY`, `GEMINI_API_KEY`, or `ANTHROPIC_API_KEY`).

Key settings in [`config.py`](src/agentic_sql/config.py):
- **LLM & Embeddings**: `LLM_PROVIDER`, `FAST_MODEL`, `STRONG_MODEL`, `LLM_TIMEOUT_SECONDS` (`30.0`), `LLM_MAX_TRANSPORT_RETRIES` (`1`), `EMBEDDING_PROVIDER` (`auto`), `EMBEDDING_MODEL` (`BAAI/bge-small-en-v1.5`).
- **Storage & Cache**: `DUCKDB_PATH` (`data/warehouse.duckdb`), `REDIS_URL` (`redis://localhost:6379/0`), `SEMANTIC_CACHE_ENABLED` (`true`), `SEMANTIC_CACHE_THRESHOLD` (`0.90`), `TRACE_HISTORY_PATH` (`data/query_traces.jsonl`), `TRACE_HISTORY_MAX_ENTRIES` (`500`).
- **Guardrails & API**: `MAX_QUERY_ROWS` (`1000`), `MAX_RETRIES` (`3`), `MAX_JOIN_COUNT` (`8`), `MAX_AST_DEPTH` (`25`), `QUERY_TIMEOUT_SECONDS` (`10.0`), `CORS_ORIGINS` (`["*"]`).

### 3. Run the Application

**Single-server mode** (FastAPI serves both `/api/*` and the prebuilt `frontend/dist` bundle at `http://127.0.0.1:8000`):
```powershell
agentic-sql serve
```

**Development mode** (hot-reload backend + Vite dev server on `http://localhost:5173`):
```powershell
# Terminal 1
uvicorn agentic_sql.backend.app:app --reload --host 127.0.0.1 --port 8000

# Terminal 2
cd frontend
npm install
npm run dev
```

When modifying frontend code, rebuild the production bundle served by `agentic-sql serve`:
```powershell
cd frontend
npm run build
```

### Frontend Views
- **Workspace** — Telemetry summary cards, natural-language query workbench, auto-selected charts (`kpi`, `line`, `pie`, `bar`), sortable/filterable results table with CSV export, and validated DuckDB SQL.
- **Trace history** — Persistent, searchable log of executed queries with step-by-step stage timings, linked tables, SQL, and one-click re-run.
- **Schema catalog** — Domain-filtered explorer across all 80 tables, columns, primary/foreign keys, and PII classifications.

---

## CLI & REST API Reference

### CLI Commands ([`cli.py`](src/agentic_sql/cli.py))
- `agentic-sql init-db [--force]` — Create and seed the 80-table DuckDB warehouse.
- `agentic-sql index-schema [--force]` — Compute and cache table embeddings in `data/schema_embeddings.npz`.
- `agentic-sql ask "<question>" [--no-cache]` — Execute a query and print SQL, insights, and results.
- `agentic-sql serve [--host 127.0.0.1] [--port 8000]` — Start the FastAPI server.

### REST Endpoints ([`app.py`](src/agentic_sql/backend/app.py))
- `GET /api/health` — Active provider, models, embedding backend, cache backend, and table/domain counts.
- `POST /api/query` — Execute a query (`{"question": "...", "use_cache": true}`) and return `QueryResponse`.
- `POST /api/query/stream` — SSE stream emitting `step` events and the final `result`.
- `GET /api/traces` — List persisted query traces (`limit`, `offset`, `status`, `q` filters).
- `GET /api/traces/{trace_id}` — Retrieve a single trace record.
- `DELETE /api/traces` — Clear persisted trace history.
- `GET /api/schema` — List the 80 tables grouped by domain and canonical semantic metrics.
- `GET /api/telemetry` — Aggregated latency percentiles, cache hit rates, tier split, and LLM spend.

---

## Verification

```powershell
# Backend unit & integration tests
pytest -v

# Python linting
ruff check src tests

# Frontend TypeScript check & production build
cd frontend
npm run build
```
