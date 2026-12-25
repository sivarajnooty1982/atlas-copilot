from __future__ import annotations

import asyncio
import sqlite3
from contextlib import closing
from pathlib import Path

from atlas_copilot.summarization import RequestTelemetry


class TelemetryStore:
    """Persist per-request model usage and cost in a local SQLite database."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = asyncio.Lock()

    async def record(self, event: RequestTelemetry) -> None:
        async with self._lock:
            await asyncio.to_thread(self._record_sync, event)

    async def list_records(self) -> list[RequestTelemetry]:
        async with self._lock:
            return await asyncio.to_thread(self._list_sync)

    def _connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path, timeout=5.0)
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS llm_telemetry (
                request_id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                model TEXT NOT NULL,
                input_tokens INTEGER NOT NULL,
                output_tokens INTEGER NOT NULL,
                estimated_cost_usd REAL NOT NULL,
                cost_usd REAL NOT NULL,
                attempts INTEGER NOT NULL,
                status TEXT NOT NULL,
                error TEXT
            )
            """
        )
        return connection

    def _record_sync(self, event: RequestTelemetry) -> None:
        with closing(self._connect()) as connection:
            with connection:
                connection.execute(
                    """
                    INSERT INTO llm_telemetry (
                        request_id, created_at, model, input_tokens, output_tokens,
                        estimated_cost_usd, cost_usd, attempts, status, error
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        event.request_id,
                        event.created_at,
                        event.model,
                        event.input_tokens,
                        event.output_tokens,
                        event.estimated_cost_usd,
                        event.cost_usd,
                        event.attempts,
                        event.status,
                        event.error,
                    ),
                )

    def _list_sync(self) -> list[RequestTelemetry]:
        with closing(self._connect()) as connection:
            connection.row_factory = sqlite3.Row
            rows = connection.execute(
                "SELECT * FROM llm_telemetry ORDER BY created_at, request_id"
            ).fetchall()
        return [
            RequestTelemetry(
                request_id=row["request_id"],
                created_at=row["created_at"],
                model=row["model"],
                input_tokens=row["input_tokens"],
                output_tokens=row["output_tokens"],
                estimated_cost_usd=row["estimated_cost_usd"],
                cost_usd=row["cost_usd"],
                attempts=row["attempts"],
                status=row["status"],
                error=row["error"],
            )
            for row in rows
        ]