import logging
from pathlib import Path

import httpx
import pytest
from httpx import Response

from atlas_copilot.errors import IngestionError
from atlas_copilot.ingest import (
    CorpusRecord,
    check_corpus_quality,
    load_csv_tickets,
    load_markdown,
    load_rest_tickets,
    merge_corpus,
)


def test_markdown_loader_uses_heading_and_skips_blank_file(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    valid = tmp_path / "setup.md"
    valid.write_text("# Setup\n\nRestart the service.\n", encoding="utf-8")
    blank = tmp_path / "empty.md"
    blank.write_text("  \n", encoding="utf-8")

    with caplog.at_level(logging.WARNING):
        records = load_markdown([valid, blank])

    assert len(records) == 1
    assert records[0].record_id == "document:setup"
    assert records[0].title == "Setup"
    assert "Skipping Markdown file" in caplog.text


def test_csv_loader_skips_malformed_row(tmp_path: Path) -> None:
    csv_path = tmp_path / "tickets.csv"
    csv_path.write_text(
        "id,subject,description,status\n"
        "T-1,Login,Reset link expired,open\n"
        "T-2, ,Missing subject,open\n",
        encoding="utf-8",
    )

    records = load_csv_tickets(csv_path)

    assert len(records) == 1
    assert records[0].record_id == "ticket:T-1"
    assert records[0].kind == "ticket"


def test_csv_loader_rejects_missing_required_header(tmp_path: Path) -> None:
    csv_path = tmp_path / "bad.csv"
    csv_path.write_text("id,title\nT-1,Login\n", encoding="utf-8")

    with pytest.raises(IngestionError, match="columns"):
        load_csv_tickets(csv_path)


def test_merge_corpus_keeps_first_duplicate_and_checks_quality() -> None:
    first = CorpusRecord(
        record_id="ticket:T-1",
        kind="ticket",
        title="Login",
        content="Reset link expired",
        source="csv:tickets.csv",
    )
    duplicate = first.model_copy(update={"source": "rest:/tickets"})

    merged = merge_corpus([first], [duplicate])

    assert merged == [first]


def test_quality_check_rejects_empty_corpus() -> None:
    with pytest.raises(IngestionError, match="empty"):
        check_corpus_quality([])


def test_rest_loader_retries_429_and_reads_next_page() -> None:
    seen_pages: list[int] = []
    first_page_attempts = 0

    def handler(request: httpx.Request) -> Response:
        nonlocal first_page_attempts
        page = int(request.url.params["page"])
        seen_pages.append(page)
        if page == 1:
            first_page_attempts += 1
            if first_page_attempts == 1:
                return Response(429, request=request)
            return Response(
                200,
                json={
                    "items": [
                        {
                            "id": "T-1",
                            "subject": "Login",
                            "description": "Reset link expired",
                        },
                        {"id": "", "subject": "Bad", "description": "Bad row"},
                    ],
                    "next_page": 2,
                },
                request=request,
            )
        return Response(200, json={"items": [], "next_page": None}, request=request)

    sleeps: list[float] = []
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        records = load_rest_tickets(
            client,
            "https://example.test/tickets",
            sleep=sleeps.append,
        )

    assert seen_pages == [1, 1, 2]
    assert sleeps == [0.5]
    assert [record.record_id for record in records] == ["ticket:T-1"]


def test_rest_loader_stops_after_retry_limit_on_timeout() -> None:
    calls = 0

    def handler(request: httpx.Request) -> Response:
        nonlocal calls
        calls += 1
        raise httpx.ReadTimeout("simulated timeout", request=request)

    sleeps: list[float] = []
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(IngestionError, match="after 2 attempts"):
            load_rest_tickets(
                client,
                "https://example.test/tickets",
                max_retries=2,
                sleep=sleeps.append,
            )

    assert calls == 2
    assert sleeps == [0.5]


def test_rest_loader_does_not_retry_not_found() -> None:
    calls = 0

    def handler(request: httpx.Request) -> Response:
        nonlocal calls
        calls += 1
        return Response(404, request=request)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(IngestionError, match="HTTP 404"):
            load_rest_tickets(client, "https://example.test/tickets")

    assert calls == 1