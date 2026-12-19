from typing import Literal

from pydantic import BaseModel, ConfigDict, field_validator


class TicketPayload(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    subject: str
    description: str
    status: Literal["open", "in_progress", "resolved"] = "open"

    @field_validator("id", "subject", "description")
    @classmethod
    def require_nonblank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("must not be blank")
        return value


class MarkdownPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    title: str
    content: str
    source: str

    @field_validator("id", "title", "content", "source")
    @classmethod
    def require_nonblank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("must not be blank")
        return value


class CorpusRecord(BaseModel):
    """One normalized record, regardless of its original input format."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    record_id: str
    kind: Literal["ticket", "document"]
    title: str
    content: str
    source: str

    @field_validator("record_id", "title", "content", "source")
    @classmethod
    def require_nonblank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("must not be blank")
        return value


class TicketPage(BaseModel):
    """Expected API response: items plus the next page number, or null."""

    items: list[dict[str, object]]
    next_page: int | None = None

    @field_validator("next_page")
    @classmethod
    def require_positive_page(cls, value: int | None) -> int | None:
        if value is not None and value < 1:
            raise ValueError("next_page must be positive")
        return value