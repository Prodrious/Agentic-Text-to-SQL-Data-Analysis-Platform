"""Persistent JSONL trace history store for every query executed by the pipeline."""

from __future__ import annotations

import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from uuid import uuid4

from pydantic import ValidationError

from agentic_sql.agents.models import QueryResponse, TraceRecord

TraceSource = Literal["api", "sse", "cli", "pipeline"]


class TraceStore:
    """Thread-safe JSONL store keeping bounded per-query execution traces."""

    def __init__(self, path: Path | str | None = None, *, max_entries: int = 500) -> None:
        self.path = Path(path) if path else None
        self.max_entries = max(10, max_entries)
        self._lock = threading.Lock()
        self._entries: list[TraceRecord] = self._load_existing()

    def _load_existing(self) -> list[TraceRecord]:
        if self.path is None or not self.path.exists():
            return []
        loaded: list[TraceRecord] = []
        try:
            with self.path.open("r", encoding="utf-8") as fh:
                for line in fh:
                    raw = line.strip()
                    if not raw:
                        continue
                    try:
                        loaded.append(TraceRecord.model_validate_json(raw))
                    except ValidationError:
                        continue
        except OSError:
            return []
        return loaded[-self.max_entries :]

    def _rewrite_file(self) -> None:
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("w", encoding="utf-8") as fh:
            for item in self._entries:
                fh.write(item.model_dump_json() + "\n")

    def record(self, response: QueryResponse, *, source: TraceSource = "pipeline") -> TraceRecord:
        """Assign trace_id/timestamp if needed and persist a TraceRecord."""
        trace_id = response.trace_id or uuid4().hex[:12]
        timestamp = response.timestamp or datetime.now(timezone.utc).isoformat()
        response.trace_id = trace_id
        response.timestamp = timestamp

        entry = TraceRecord(
            trace_id=trace_id,
            timestamp=timestamp,
            source=source,
            question=response.question,
            status=response.status,
            intent=response.intent,
            sql=response.sql,
            row_count=response.row_count,
            insight=response.insight,
            selected_tables=list(response.selected_tables),
            matched_metrics=list(response.matched_metrics),
            masked_pii_columns=dict(response.masked_pii_columns),
            cache_hit=response.cache_hit,
            cache_type=response.cache_type,
            cache_similarity=response.cache_similarity,
            cache_backend=response.cache_backend,
            model_tier=response.model_tier,
            model_used=response.model_used,
            retries_used=response.retries_used,
            total_latency_ms=response.total_latency_ms,
            llm_cost_usd=response.llm_cost_usd,
            error_message=response.error_message,
            steps=list(response.steps),
        )

        with self._lock:
            self._entries.append(entry)
            if len(self._entries) > self.max_entries:
                self._entries = self._entries[-self.max_entries :]
                self._rewrite_file()
            elif self.path is not None:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self.path.open("a", encoding="utf-8") as fh:
                    fh.write(entry.model_dump_json() + "\n")

        return entry

    def list_traces(
        self,
        *,
        limit: int = 100,
        offset: int = 0,
        status: str | None = None,
        search: str | None = None,
    ) -> tuple[list[TraceRecord], int]:
        """Return newest-first traces matching optional status/search filters and total count."""
        with self._lock:
            items = list(reversed(self._entries))

        if status and status != "all":
            items = [t for t in items if t.status == status]

        if search and search.strip():
            q = search.strip().lower()
            items = [
                t
                for t in items
                if q in t.question.lower()
                or (t.sql and q in t.sql.lower())
                or any(q in tbl.lower() for tbl in t.selected_tables)
                or q in t.trace_id.lower()
            ]

        total = len(items)
        safe_offset = max(0, offset)
        safe_limit = max(1, min(limit, 500))
        return items[safe_offset : safe_offset + safe_limit], total

    def get_trace(self, trace_id: str) -> TraceRecord | None:
        """Fetch a single trace record by trace_id."""
        with self._lock:
            for item in reversed(self._entries):
                if item.trace_id == trace_id:
                    return item
        return None

    def clear(self) -> int:
        """Remove all stored traces from memory and disk."""
        with self._lock:
            count = len(self._entries)
            self._entries.clear()
            if self.path is not None and self.path.exists():
                self.path.unlink()
            return count
