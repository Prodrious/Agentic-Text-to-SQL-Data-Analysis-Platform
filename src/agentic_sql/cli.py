"""Rich CLI for initializing the 80-table warehouse, querying, and serving."""

from __future__ import annotations

import typer
import uvicorn
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from agentic_sql.agents.pipeline import AgenticSqlPipeline
from agentic_sql.config import get_settings
from agentic_sql.rag.schema_retriever import SchemaRetriever
from agentic_sql.warehouse.seed import seed_database

app = typer.Typer(name="agentic-sql", help="Agentic Text-to-SQL and Data Analysis Platform CLI.")
console = Console()


@app.command("init-db")
def init_db(force: bool = typer.Option(False, "--force", help="Recreate and reseed the DuckDB warehouse.")) -> None:
    """Create and seed the 80-table DuckDB enterprise warehouse."""
    settings = get_settings()
    path = seed_database(settings.duckdb_path, force=force)
    console.print(f"[green]Initialized 80-table DuckDB warehouse at:[/green] {path.resolve()}")


@app.command("index-schema")
def index_schema(force: bool = typer.Option(False, "--force", help="Force rebuild of table embedding cache.")) -> None:
    """Pre-compute and cache neural embeddings for all 80 warehouse tables."""
    settings = get_settings()
    retriever = SchemaRetriever.from_settings(settings)
    if force:
        rows, dims = retriever.rebuild_index()
        cache_state = "rebuilt"
    else:
        rows, dims = retriever._vector_matrix.shape
        cache_state = "loaded from cache" if retriever.embedding_cache_hit else "computed and cached"
    console.print(
        f"[green]Schema index {cache_state}:[/green] {rows} tables x {dims} dims "
        f"| backend={retriever.embedding_provider.backend_name} "
        f"| model={retriever.embedding_provider.model_id} "
        f"| path={settings.embedding_cache_path}"
    )


@app.command("ask")
def ask(
    question: str = typer.Argument(..., help="Natural-language analytics question."),
    no_cache: bool = typer.Option(False, "--no-cache", help="Bypass Redis cache."),
) -> None:
    """Run an NL-to-SQL query through the multi-agent pipeline."""
    pipeline = AgenticSqlPipeline()
    res = pipeline.run(question, use_cache=not no_cache, source="cli")

    if res.status != "success":
        console.print(Panel(f"[red]{res.status.upper()}[/red]: {res.error_message}", title="Guardrail / Error"))
        raise typer.Exit(code=1)

    console.print(Panel(res.sql or "", title=f"Generated DuckDB SQL (tier={res.model_tier}, cache_hit={res.cache_hit}, retries={res.retries_used})"))
    console.print(f"[bold cyan]Insight:[/bold cyan] {res.insight}")
    console.print(f"[dim]Tables: {', '.join(res.selected_tables)} | Latency: {res.total_latency_ms}ms | Cost: ${res.llm_cost_usd:.6f}[/dim]")

    if res.rows:
        tbl = Table(show_header=True, header_style="bold magenta")
        for col in res.columns:
            tbl.add_column(col)
        for row in res.rows[:20]:
            tbl.add_row(*(str(row.get(c, "")) for c in res.columns))
        console.print(tbl)


@app.command("serve")
def serve(
    host: str = typer.Option("127.0.0.1", help="Bind host"),
    port: int = typer.Option(8000, help="Bind port"),
) -> None:
    """Start the FastAPI backend server."""
    uvicorn.run("agentic_sql.backend.app:app", host=host, port=port, reload=False)


if __name__ == "__main__":
    app()
