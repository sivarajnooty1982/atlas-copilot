from dataclasses import dataclass
from math import isfinite
from typing import Literal

from atlas_copilot.errors import ValidationError

TicketStatus = Literal["open", "in_progress", "resolved"]
AgentRunStatus = Literal["queued", "running", "succeeded", "failed"]


def _require_text(value: str, field_name: str) -> None:
    if not value.strip():
        raise ValidationError(f"{field_name} must not be blank")


@dataclass(frozen=True, slots=True)
class Ticket:
    id: str
    subject: str
    description: str
    status: TicketStatus = "open"

    def __post_init__(self) -> None:
        _require_text(self.id, "id")
        _require_text(self.subject, "subject")
        _require_text(self.description, "description")
        if self.status not in ("open", "in_progress", "resolved"):
            raise ValidationError(f"unsupported ticket status: {self.status}")


@dataclass(frozen=True, slots=True)
class Document:
    id: str
    title: str
    content: str
    source: str

    def __post_init__(self) -> None:
        _require_text(self.id, "id")
        _require_text(self.title, "title")
        _require_text(self.content, "content")
        _require_text(self.source, "source")


@dataclass(frozen=True, slots=True)
class Answer:
    text: str
    citations: tuple[str, ...] = ()
    confidence: float = 1.0

    def __post_init__(self) -> None:
        _require_text(self.text, "text")
        if not isfinite(self.confidence) or not 0.0 <= self.confidence <= 1.0:
            raise ValidationError("confidence must be finite and between 0 and 1")
        for citation in self.citations:
            _require_text(citation, "citation")


@dataclass(frozen=True, slots=True)
class AgentRun:
    id: str
    agent_name: str
    status: AgentRunStatus = "queued"
    error: str | None = None

    def __post_init__(self) -> None:
        _require_text(self.id, "id")
        _require_text(self.agent_name, "agent_name")
        if self.status not in ("queued", "running", "succeeded", "failed"):
            raise ValidationError(f"unsupported agent run status: {self.status}")
        if self.status == "failed":
            if self.error is None:
                raise ValidationError("failed runs must include an error")
            _require_text(self.error, "error")
        elif self.error is not None:
            raise ValidationError("only failed runs may include an error")


__all__ = [
    "AgentRun",
    "AgentRunStatus",
    "Answer",
    "Document",
    "Ticket",
    "TicketStatus",
]