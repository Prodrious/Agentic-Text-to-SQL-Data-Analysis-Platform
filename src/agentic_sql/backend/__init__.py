"""FastAPI serving layer for Agentic SQL platform."""

from agentic_sql.backend.app import app, create_app

__all__ = ["app", "create_app"]
