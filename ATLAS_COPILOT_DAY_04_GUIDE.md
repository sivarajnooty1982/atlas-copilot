# Atlas Copilot: Day 4 Step-by-Step Guide

**Async Python and the Service Layer**

Day 4 turns the Day 3 ingestion package into a running HTTP service. This guide builds a FastAPI app around the existing Markdown, CSV, and REST loaders, adds bounded asynchronous work, and packages the service in Docker.

Run project commands from the repository directory:

```powershell
Set-Location D:\Project\AgenticProject\atlas-copilot
```

## 1. Start from the Day 3 project

Confirm that the Day 3 ingestion package is present and review any local changes before starting. Do not stage generated `.coverage` data.

```powershell
git status --short
Get-ChildItem src\atlas_copilot\ingest
```

## 2. Add the API server dependencies

FastAPI defines the HTTP routes and Pydantic contracts. Uvicorn runs the ASGI application. The existing HTTPX dependency remains in use by the REST loader.

```powershell
uv add fastapi uvicorn
```

This updates `pyproject.toml` and `uv.lock`.

## 3. Create the FastAPI module

Create `src/atlas_copilot/api.py`. Start with the imports and request/response contracts below. `extra="forbid"` rejects unexpected request fields, and `require_source` prevents an empty ingestion request.

```python
from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from functools import partial
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator

from atlas_copilot.errors import IngestionError
from atlas_copilot.ingest import (
    CorpusRecord,
    load_csv_tickets,
    load_markdown,
    load_rest_from_environment,
    merge_corpus,
)


class HealthResponse(BaseModel):
    status: str = "ok"


class IngestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    markdown_paths: list[Path] = Field(default_factory=list)
    csv_paths: list[Path] = Field(default_factory=list)
    include_rest: bool = False

    @model_validator(mode="after")
    def require_source(self) -> IngestRequest:
        if not (self.markdown_paths or self.csv_paths or self.include_rest):
            raise ValueError("at least one ingestion source is required")
        return self


class IngestResponse(BaseModel):
    ingested: int
    total_documents: int


class DocumentsResponse(BaseModel):
    items: list[CorpusRecord]
    total: int
    offset: int
    limit: int
```

## 4. Create the app and protect the data directory

Add `create_app` below the contracts. The semaphore is shared by all requests handled by this app. File paths are resolved beneath `ATLAS_DATA_DIR`; traversal such as `../private.txt` is rejected.

```python
def create_app(
    *,
    max_concurrency: int = 5,
    data_dir: Path | None = None,
) -> FastAPI:
    if max_concurrency < 1:
        raise ValueError("max_concurrency must be at least 1")
    source_root = (
        data_dir or Path(os.environ.get("ATLAS_DATA_DIR", "/data"))
    ).resolve()

    def resolve_source(path: Path) -> Path:
        resolved = (
            (source_root / path).resolve() if not path.is_absolute() else path.resolve()
        )
        if not resolved.is_relative_to(source_root):
            raise HTTPException(
                status_code=422,
                detail="ingestion paths must stay inside ATLAS_DATA_DIR",
            )
        return resolved

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        application.state.documents = {}
        application.state.documents_lock = asyncio.Lock()
        application.state.ingest_semaphore = asyncio.Semaphore(max_concurrency)
        yield

    app = FastAPI(
        title="Atlas Copilot API",
        description="Async service for ingesting and browsing the Atlas corpus.",
        version="0.1.0",
        lifespan=lifespan,
    )

    @app.get("/health", response_model=HealthResponse, tags=["health"])
    async def health() -> HealthResponse:
        return HealthResponse()

    # Add the ingestion and document routes from the next steps here.
```

## 5. Add the asynchronous ingestion endpoint

Continue inside `create_app`, directly after the health route. Each source loader runs in a worker thread so synchronous disk and HTTP operations do not block the event loop. The semaphore limits active source loads to five by default. The REST loader already retries rate-limit, server, and transport failures with a bounded retry count.

```python
    @app.post("/ingest", response_model=IngestResponse, tags=["ingestion"])
    async def ingest(
        payload: IngestRequest,
        request: Request,
    ) -> IngestResponse:
        loaders: list[Callable[[], list[CorpusRecord]]] = []
        loaders.extend(
            partial(load_markdown, [resolve_source(path)])
            for path in payload.markdown_paths
        )
        loaders.extend(
            partial(load_csv_tickets, resolve_source(path))
            for path in payload.csv_paths
        )
        if payload.include_rest:
            loaders.append(load_rest_from_environment)

        async def run_limited(
            loader: Callable[[], list[CorpusRecord]],
        ) -> list[CorpusRecord]:
            async with request.app.state.ingest_semaphore:
                return await asyncio.to_thread(loader)

        try:
            batches = await asyncio.gather(*(run_limited(loader) for loader in loaders))
        except IngestionError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

        records = merge_corpus(*batches) if any(batches) else []
        documents: dict[str, CorpusRecord] = request.app.state.documents
        added = 0
        async with request.app.state.documents_lock:
            for record in records:
                if record.record_id not in documents:
                    documents[record.record_id] = record
                    added += 1

            total_documents = len(documents)

        return IngestResponse(ingested=added, total_documents=total_documents)
```

The response reports how many new records were added and the current corpus size. Duplicate IDs are not counted twice. Invalid request bodies receive HTTP 422; an ingestion source failure receives HTTP 502.

## 6. Add document listing and publish the app

Continue inside `create_app` after the ingestion route. Pagination is bounded so a caller cannot request an unlimited response. Then return the app and expose a module-level application for Uvicorn.

```python
    @app.get("/documents", response_model=DocumentsResponse, tags=["documents"])
    async def documents(
        request: Request,
        offset: int = Query(default=0, ge=0),
        limit: int = Query(default=20, ge=1, le=100),
    ) -> DocumentsResponse:
        stored: dict[str, CorpusRecord] = request.app.state.documents
        items = sorted(stored.values(), key=lambda record: record.record_id)
        return DocumentsResponse(
            items=items[offset : offset + limit],
            total=len(items),
            offset=offset,
            limit=limit,
        )

    return app


app = create_app()
```

FastAPI generates the OpenAPI schema automatically. The interactive API explorer is available at `/docs`, and the raw schema is at `/openapi.json`.

## 7. Add API tests

Create `tests/test_api.py`. These tests verify health and OpenAPI, ingestion and listing, request validation, path confinement, and the configured concurrency limit.

```python
import asyncio
from pathlib import Path

from fastapi.testclient import TestClient

import atlas_copilot.api as api
from atlas_copilot.api import create_app


def test_health_openapi_and_documented_routes() -> None:
    with TestClient(create_app()) as client:
        assert client.get("/health").json() == {"status": "ok"}

        schema = client.get("/openapi.json").json()
        assert {"/health", "/ingest", "/documents"}.issubset(schema["paths"])


def test_ingest_markdown_and_list_documents(tmp_path: Path) -> None:
    markdown_file = tmp_path / "setup.md"
    markdown_file.write_text("# Setup\n\nRestart the service.\n", encoding="utf-8")

    with TestClient(create_app(data_dir=tmp_path)) as client:
        response = client.post(
            "/ingest",
            json={"markdown_paths": [markdown_file.name]},
        )

        assert response.status_code == 200
        assert response.json() == {"ingested": 1, "total_documents": 1}
        documents = client.get("/documents").json()
        assert documents["total"] == 1
        assert documents["items"][0]["record_id"] == "document:setup"


def test_ingest_rejects_request_without_sources() -> None:
    with TestClient(create_app()) as client:
        response = client.post("/ingest", json={})

    assert response.status_code == 422


def test_ingest_rejects_path_outside_data_directory(tmp_path: Path) -> None:
    with TestClient(create_app(data_dir=tmp_path)) as client:
        response = client.post(
            "/ingest",
            json={"markdown_paths": ["../outside.md"]},
        )

    assert response.status_code == 422


def test_ingestion_concurrency_is_bounded(monkeypatch) -> None:
    active = 0
    peak = 0

    async def fake_to_thread(loader, *args):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        await asyncio.sleep(0.01)
        active -= 1
        return []

    monkeypatch.setattr(api.asyncio, "to_thread", fake_to_thread)

    with TestClient(create_app(max_concurrency=2)) as client:
        response = client.post(
            "/ingest",
            json={"markdown_paths": ["a.md", "b.md", "c.md", "d.md"]},
        )

    assert response.status_code == 200
    assert peak == 2
```

Run the API tests, then the full suite. The full suite is important because the repository enforces an 80% total coverage threshold.

```powershell
uv run pytest tests/test_api.py --no-cov -q
uv run pytest -q
```

## 8. Run and exercise the API locally

Create a data directory, place Markdown or CSV files in it, and point `ATLAS_DATA_DIR` there. For REST ingestion, set `ATLAS_TICKETS_API_URL`; set `ATLAS_API_TOKEN` if the upstream requires a bearer token.

```powershell
New-Item -ItemType Directory -Force .\data | Out-Null
$env:ATLAS_DATA_DIR = Join-Path $PWD "data"
uv run uvicorn atlas_copilot.api:app --reload
```

In a second terminal, check health and ingest a file located inside `data`:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health

$body = @{ markdown_paths = @("handbook.md") } | ConvertTo-Json
Invoke-RestMethod -Method Post `
    -Uri http://127.0.0.1:8000/ingest `
    -ContentType "application/json" `
    -Body $body

Invoke-RestMethod http://127.0.0.1:8000/documents
```

Open `http://127.0.0.1:8000/docs` to inspect and call the generated API interactively.

## 9. Add the Docker image

Create `Dockerfile` in the project root. The builder installs the project from the locked dependencies; the runtime stage contains only the virtual environment and exposes port 8000. `/data` is the only directory the API accepts for file ingestion.

```dockerfile
FROM python:3.13-slim AS builder

WORKDIR /app
RUN pip install --no-cache-dir uv
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN uv sync --locked --no-dev --no-editable

FROM python:3.13-slim

WORKDIR /app
COPY --from=builder /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    ATLAS_DATA_DIR=/data
RUN mkdir -p /data
VOLUME ["/data"]
EXPOSE 8000

CMD ["uvicorn", "atlas_copilot.api:app", "--host", "0.0.0.0", "--port", "8000"]
```

Create `.dockerignore` so local environments and generated coverage data are not copied into the build context:

```text
.git
.venv
__pycache__
*.py[cod]
.coverage
.pytest_cache
.mypy_cache
.ruff_cache
```

Build and run the image from the project directory. Mount the data directory at `/data`; Day 5 uses this directory for its persistent SQLite telemetry store, so the volume must be writable.

```powershell
docker build -t atlas-copilot .
docker run --rm -p 8000:8000 -v "${PWD}/data:/data" atlas-copilot
```

In another terminal, confirm the container responds:

```powershell
Invoke-RestMethod http://localhost:8000/health
```

The expected response is `status: ok`. Stop the container with `Ctrl+C`.

## 10. Run final quality checks

```powershell
uv run ruff check .
uv run mypy
uv run pytest -q
```

The finished service has validated request and response contracts, generated OpenAPI documentation, a bounded asynchronous ingestion boundary, the existing REST retry policy, and a reproducible Docker image.
