from typing import cast

import pytest
from atlas_copilot.errors import AtlasError, ValidationError

from atlas_copilot.models import (
    AgentRun,
    AgentRunStatus,
    Answer,
    Document,
    Ticket,
    TicketStatus,
)


def test_ticket_defaults_to_open() -> None:
    ticket = Ticket("T-1", "Login issue", "Cannot sign in")

    assert ticket.status == "open"


@pytest.mark.parametrize(
    ("ticket_id", "subject", "description"),
    [
        ("", "Login issue", "Cannot sign in"),
        ("T-1", "  ", "Cannot sign in"),
        ("T-1", "Login issue", ""),
    ],
)
def test_ticket_rejects_blank_fields(
    ticket_id: str, subject: str, description: str
) -> None:
    with pytest.raises(ValidationError):
        Ticket(ticket_id, subject, description)


def test_ticket_rejects_unknown_status() -> None:
    with pytest.raises(ValidationError):
        Ticket("T-1", "Login issue", "Cannot sign in", cast(TicketStatus, "closed"))


def test_document_accepts_valid_data() -> None:
    document = Document("D-1", "Setup", "Setup instructions", "wiki/setup")

    assert document.source == "wiki/setup"


@pytest.mark.parametrize(
    ("document_id", "title", "content", "source"),
    [
        ("", "Setup", "Instructions", "wiki/setup"),
        ("D-1", " ", "Instructions", "wiki/setup"),
        ("D-1", "Setup", "", "wiki/setup"),
        ("D-1", "Setup", "Instructions", "  "),
    ],
)
def test_document_rejects_blank_fields(
    document_id: str, title: str, content: str, source: str
) -> None:
    with pytest.raises(ValidationError):
        Document(document_id, title, content, source)


def test_answer_accepts_citations_and_confidence() -> None:
    answer = Answer("Restart the service.", ("D-1",), 0.9)

    assert answer.citations == ("D-1",)
    assert answer.confidence == 0.9


def test_answer_rejects_blank_text() -> None:
    with pytest.raises(ValidationError):
        Answer(" ")


@pytest.mark.parametrize("confidence", [-0.1, 1.1, float("nan"), float("inf")])
def test_answer_rejects_invalid_confidence(confidence: float) -> None:
    with pytest.raises(ValidationError):
        Answer("An answer", confidence=confidence)


def test_answer_rejects_blank_citation() -> None:
    with pytest.raises(ValidationError):
        Answer("An answer", citations=("D-1", " "))


def test_agent_run_defaults_to_queued() -> None:
    run = AgentRun("R-1", "support-agent")

    assert run.status == "queued"


@pytest.mark.parametrize("status", ["queued", "running", "succeeded"])
def test_agent_run_accepts_non_failed_statuses(status: str) -> None:
    run = AgentRun("R-1", "support-agent", cast(AgentRunStatus, status))

    assert run.status == status


def test_failed_agent_run_requires_error() -> None:
    with pytest.raises(ValidationError):
        AgentRun("R-1", "support-agent", "failed")


def test_failed_agent_run_accepts_error() -> None:
    run = AgentRun("R-1", "support-agent", "failed", "Timed out")

    assert run.error == "Timed out"


def test_non_failed_agent_run_rejects_error() -> None:
    with pytest.raises(ValidationError):
        AgentRun("R-1", "support-agent", "running", "Unexpected error")


def test_domain_errors_share_atlas_base() -> None:
    assert issubclass(ValidationError, AtlasError)