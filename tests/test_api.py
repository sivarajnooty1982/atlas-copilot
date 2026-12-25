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