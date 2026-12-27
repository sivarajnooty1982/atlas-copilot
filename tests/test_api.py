import asyncio
import json
import sqlite3
from collections.abc import Sequence
from contextlib import closing
from pathlib import Path

from fastapi.testclient import TestClient

import atlas_copilot.api as api
from atlas_copilot.api import create_app
from atlas_copilot.summarization import ModelCompletion, Summarizer
from atlas_copilot.telemetry import TelemetryStore


class FakeProvider:
    model = "test-model"

    async def complete(
        self,
        messages: Sequence[dict[str, str]],
        *,
        max_output_tokens: int,
    ) -> ModelCompletion:
        del messages, max_output_tokens
        return ModelCompletion(
            json.dumps(
                {
                    "severity": "high",
                    "category": "authentication",
                    "entities": ["reset link"],
                    "summary": "The reset link has expired.",
                }
            ),
            self.model,
            100,
            40,
        )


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


def test_summarize_returns_validated_result_and_persists_telemetry(
    tmp_path: Path,
) -> None:
    telemetry_path = tmp_path / "telemetry.sqlite3"
    app = create_app(
        summarizer=Summarizer(FakeProvider()),
        telemetry_store=TelemetryStore(telemetry_path),
    )

    with TestClient(app) as client:
        response = client.post(
            "/summarize",
            json={
                "ticket_id": "T-101",
                "subject": "Reset link expired",
                "description": "The customer cannot sign in.",
            },
        )

    assert response.status_code == 200
    assert response.json() == {
        "severity": "high",
        "category": "authentication",
        "entities": ["reset link"],
        "summary": "The reset link has expired.",
    }
    assert response.headers["x-request-id"]
    with closing(sqlite3.connect(telemetry_path)) as connection:
        row = connection.execute(
            "SELECT model, input_tokens, output_tokens, attempts, status "
            "FROM llm_telemetry"
        ).fetchone()
    assert row == ("test-model", 100, 40, 1, "succeeded")


def test_agent_v3_approval_and_deny(tmp_path: Path) -> None:
    app = create_app(
        data_dir=tmp_path,
        summarizer=Summarizer(FakeProvider()),
        telemetry_store=TelemetryStore(tmp_path / "telemetry.sqlite3"),
    )

    with TestClient(app) as client:
        approved_stream = client.post(
            "/agent/v3/stream",
            json={
                "question": "Send an update to support operations",
                "session_id": "approved-v3",
            },
        )
        approved = client.post(
            "/agent/v3/approval",
            json={"session_id": "approved-v3", "approved": True},
        )

        denied_stream = client.post(
            "/agent/v3/stream",
            json={"question": "Publish a support change", "session_id": "denied-v3"},
        )
        denied = client.post(
            "/agent/v3/approval",
            json={"session_id": "denied-v3", "approved": False},
        )

    assert approved_stream.status_code == 200
    assert "event: approval" in approved_stream.text
    assert "awaiting_approval" in approved_stream.text
    assert approved.status_code == 200
    assert approved.json()["status"] == "completed"
    assert len(approved.json()["external_writes"]) == 1
    assert denied_stream.status_code == 200
    assert denied.status_code == 200
    assert denied.json()["status"] == "denied"
    assert denied.json()["external_writes"] == []


def test_agent_v2_stream_and_resume(tmp_path: Path) -> None:
    app = create_app(
        data_dir=tmp_path,
        summarizer=Summarizer(FakeProvider()),
        telemetry_store=TelemetryStore(tmp_path / "telemetry.sqlite3"),
    )

    with TestClient(app) as client:
        streamed = client.post(
            "/agent/v2/stream",
            json={"question": "What is 12 + 3?", "session_id": "graph-thread"},
        )
        resumed = client.post(
            "/agent/resume",
            json={"question": "What is 12 + 3?", "session_id": "graph-thread"},
        )

    assert streamed.status_code == 200
    assert "event: node" in streamed.text
    assert "event: trace" in streamed.text
    assert "Calculation result: 15" in streamed.text
    assert resumed.status_code == 200
    assert resumed.json()["status"] == "completed"
    assert resumed.json()["steps"]


def test_agent_stream_emits_bounded_trace_and_answer(tmp_path: Path) -> None:
    app = create_app(
        data_dir=tmp_path,
        summarizer=Summarizer(FakeProvider()),
        telemetry_store=TelemetryStore(tmp_path / "telemetry.sqlite3"),
    )

    with TestClient(app) as client:
        response = client.post(
            "/agent/stream",
            json={"question": "What is 12 + 3?", "max_steps": 6, "max_cost": 0.01},
        )

    assert response.status_code == 200
    assert "event: trace" in response.text
    assert "calculator" in response.text
    assert "event: token" in response.text
    assert "Calculation" in response.text
    assert " 15" in response.text


def test_chat_stream_emits_status_tokens_and_done(tmp_path: Path) -> None:
    app = create_app(
        summarizer=Summarizer(FakeProvider()),
        telemetry_store=TelemetryStore(tmp_path / "telemetry.sqlite3"),
    )

    with TestClient(app) as client:
        response = client.post(
            "/chat/stream",
            json={
                "ticket_id": "T-103",
                "subject": "Reset link expired",
                "description": "The customer cannot sign in.",
            },
        )

    assert response.status_code == 200
    assert "text/event-stream" in response.headers["content-type"]
    assert "event: status" in response.text
    assert "event: token" in response.text
    assert "event: done" in response.text


def test_ask_returns_citations_and_handles_missing_corpus_answer(
    tmp_path: Path,
) -> None:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    (data_dir / "setup.md").write_text(
        "# Password reset\n\nReset links expire after 15 minutes.",
        encoding="utf-8",
    )
    app = create_app(
        data_dir=data_dir,
        summarizer=Summarizer(FakeProvider()),
        telemetry_store=TelemetryStore(tmp_path / "telemetry.sqlite3"),
    )

    with TestClient(app) as client:
        ingested = client.post("/ingest", json={"markdown_paths": ["setup.md"]})
        cited = client.post("/ask", json={"question": "How long do reset links last?"})
        missing = client.post("/ask", json={"question": "What is the payroll policy?"})

    assert ingested.status_code == 200
    assert cited.status_code == 200
    assert cited.json()["citations"][0]["title"] == "Password reset"
    assert "[1]" in cited.json()["answer"]
    assert missing.status_code == 200
    assert missing.json()["citations"] == []
    assert "could not find an answer" in missing.json()["answer"]


def test_ask_stream_uses_lcel_and_emits_sources(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    (data_dir / "security.md").write_text(
        "# Password reset\n\nReset links expire after 15 minutes.",
        encoding="utf-8",
    )
    app = create_app(
        data_dir=data_dir,
        summarizer=Summarizer(FakeProvider()),
        telemetry_store=TelemetryStore(tmp_path / "telemetry.sqlite3"),
    )

    with TestClient(app) as client:
        client.post("/ingest", json={"markdown_paths": ["security.md"]})
        response = client.post(
            "/ask/stream",
            json={"question": "How long do reset links last?", "session_id": "s-1"},
        )

    assert response.status_code == 200
    assert "event: sources" in response.text
    assert "event: token" in response.text
    assert "Password reset" in response.text


def test_ask_respects_allowed_sources(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    (data_dir / "security.md").write_text(
        "# Password reset\n\nReset links expire after 15 minutes.",
        encoding="utf-8",
    )
    app = create_app(
        data_dir=data_dir,
        summarizer=Summarizer(FakeProvider()),
        telemetry_store=TelemetryStore(tmp_path / "telemetry.sqlite3"),
    )

    with TestClient(app) as client:
        client.post("/ingest", json={"markdown_paths": ["security.md"]})
        response = client.post(
            "/ask",
            json={
                "question": "How long do reset links last?",
                "allowed_sources": ["wiki/payroll"],
            },
        )

    assert response.status_code == 200
    assert response.json()["citations"] == []


def test_summarize_persists_provider_failure(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "")
    telemetry_path = tmp_path / "telemetry.sqlite3"
    app = create_app(telemetry_path=telemetry_path)

    with TestClient(app) as client:
        response = client.post(
            "/summarize",
            json={
                "ticket_id": "T-102",
                "subject": "Cannot sign in",
                "description": "The login service is unavailable.",
            },
        )

    assert response.status_code == 502
    with closing(sqlite3.connect(telemetry_path)) as connection:
        row = connection.execute(
            "SELECT attempts, status, error FROM llm_telemetry"
        ).fetchone()
    assert row[0] == 1
    assert row[1] == "failed"
    assert "OPENAI_API_KEY" in row[2]
