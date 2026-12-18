# Agentic Text-to-SQL and Data Analysis Platform

Enterprise multi-agent NL-to-SQL and Data Analysis platform built over an **80-table DuckDB warehouse** across 8 business domains.

## Architecture Highlights
- **80-Table Enterprise Warehouse**: Synthetic seeded DuckDB schema spanning Core & Identity, E-Commerce & Catalog, Orders & Fulfillment, Subscriptions & Billing, Marketing & Attribution, Support & CRM, Finance & Accounting, and HR & Operations.
- **Hybrid Schema RAG & Semantic Layer**: BM25 lexical + dense n-gram cosine similarity with Reciprocal Rank Fusion (RRF), canonical business metric definitions (`MRR`, `ARR`, `GMV`, `AOV`, `ROAS`, `CAC`, `SLA Breach Rate`), and BFS foreign-key join graph bridge expansion.
- **Defense-in-Depth Guardrails**: Pre-execution prompt injection / Unicode homoglyph classifier, `sqlglot` AST validation (`SELECT`-only, single statement, table allowlist, dangerous DuckDB function blocklist, join/AST cost limits, `LIMIT` clamping, no `SELECT *` on PII tables), and PII projection lineage + obfuscation blocker + runtime masking.
- **Reliability & Cost Optimization**: Complexity-based model tiering (`fast` vs `strong` via LiteLLM or offline mock), 3-retry self-correction with automatic tier escalation, and Redis caching (with automatic `fakeredis` fallback).
- **Serving & UI**: FastAPI REST + SSE trace streaming backend, React/TypeScript/Vite Data Analysis Dashboard, and Typer/Rich CLI.

## Quickstart

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"

# Initialize the 80-table warehouse
agentic-sql init-db

# Ask a question from the CLI
agentic-sql ask "What is the monthly recurring revenue and ARR by subscription plan?"

# Run the backend server
agentic-sql serve
```

### Using Groq Models
Copy `.env.example` to `.env` and set your Groq API key:
```ini
LLM_PROVIDER=groq
GROQ_API_KEY=gsk_...
FAST_MODEL=groq/llama-3.1-8b-instant
STRONG_MODEL=groq/llama-3.3-70b-versatile
```

In a second terminal, start the frontend UI:
```powershell
cd frontend
npm install
npm run dev
```

## Running Tests
```powershell
pytest -v
```
