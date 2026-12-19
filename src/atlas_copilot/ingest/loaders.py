import csv
import logging
import os
import time
from collections.abc import Callable, Iterable
from pathlib import Path

import httpx
from pydantic import ValidationError as PydanticValidationError

from atlas_copilot.errors import IngestionError
from atlas_copilot.ingest.schemas import (
    CorpusRecord,
    MarkdownPayload,
    TicketPage,
    TicketPayload,
)

logger = logging.getLogger(__name__)


def _ticket_record(ticket: TicketPayload, source: str) -> CorpusRecord:
    return CorpusRecord(
        record_id=f"ticket:{ticket.id}",
        kind="ticket",
        title=ticket.subject,
        content=ticket.description,
        source=source,
    )


def load_markdown(paths: Iterable[Path]) -> list[CorpusRecord]:
    records: list[CorpusRecord] = []
    for path in paths:
        try:
            text = path.read_text(encoding="utf-8")
            title = next(
                (
                    line[2:].strip()
                    for line in text.splitlines()
                    if line.startswith("# ")
                ),
                path.stem,
            )
            document = MarkdownPayload.model_validate(
                {
                    "id": path.stem,
                    "title": title,
                    "content": text,
                    "source": path.as_posix(),
                }
            )
        except (OSError, PydanticValidationError) as exc:
            logger.warning("Skipping Markdown file %s: %s", path, exc)
            continue

        records.append(
            CorpusRecord(
                record_id=f"document:{document.id}",
                kind="document",
                title=document.title,
                content=document.content,
                source=document.source,
            )
        )
    return records


def load_csv_tickets(path: Path) -> list[CorpusRecord]:
    records: list[CorpusRecord] = []
    try:
        with path.open(encoding="utf-8", newline="") as csv_file:
            reader = csv.DictReader(csv_file)
            required = {"id", "subject", "description"}
            if reader.fieldnames is None or not required.issubset(reader.fieldnames):
                raise IngestionError(f"CSV must contain columns: {sorted(required)}")

            for row_number, row in enumerate(reader, start=2):
                try:
                    ticket = TicketPayload.model_validate(row)
                except PydanticValidationError as exc:
                    logger.warning("Skipping CSV row %s: %s", row_number, exc)
                    continue
                records.append(_ticket_record(ticket, f"csv:{path.as_posix()}"))
    except OSError as exc:
        raise IngestionError(f"Could not read CSV file {path}") from exc

    return records


def _get_page(
    client: httpx.Client,
    url: str,
    page_number: int,
    *,
    max_retries: int,
    timeout: float,
    sleep: Callable[[float], None],
) -> object:
    if max_retries < 1:
        raise ValueError("max_retries must be at least 1")

    for attempt in range(max_retries):
        try:
            response = client.get(url, params={"page": page_number}, timeout=timeout)
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as exc:
            status_code = exc.response.status_code
            retryable = status_code == 429 or status_code >= 500
            if not retryable:
                raise IngestionError(
                    f"REST API returned HTTP {exc.response.status_code}"
                ) from exc
            last_error: Exception = exc
        except httpx.TransportError as exc:
            last_error = exc

        if attempt + 1 == max_retries:
            raise IngestionError(
                f"REST page {page_number} failed after {max_retries} attempts"
            ) from last_error
        sleep(min(0.5 * (2**attempt), 4.0))

    raise IngestionError("REST retry loop exited unexpectedly")


def load_rest_tickets(
    client: httpx.Client,
    url: str,
    *,
    max_pages: int = 100,
    max_retries: int = 3,
    timeout: float = 5.0,
    sleep: Callable[[float], None] = time.sleep,
) -> list[CorpusRecord]:
    if max_pages < 1:
        raise ValueError("max_pages must be at least 1")

    records: list[CorpusRecord] = []
    page_number: int | None = 1
    visited_pages: set[int] = set()

    while page_number is not None:
        if page_number in visited_pages:
            raise IngestionError(f"REST API repeated page {page_number}")
        if len(visited_pages) >= max_pages:
            raise IngestionError(f"REST API exceeded the {max_pages}-page limit")
        visited_pages.add(page_number)

        payload = _get_page(
            client,
            url,
            page_number,
            max_retries=max_retries,
            timeout=timeout,
            sleep=sleep,
        )
        try:
            page = TicketPage.model_validate(payload)
        except PydanticValidationError as exc:
            raise IngestionError(
                f"REST page {page_number} has an invalid shape"
            ) from exc

        for row_number, row in enumerate(page.items, start=1):
            try:
                ticket = TicketPayload.model_validate(row)
            except PydanticValidationError as exc:
                logger.warning(
                    "Skipping REST page %s item %s: %s", page_number, row_number, exc
                )
                continue
            records.append(_ticket_record(ticket, f"rest:{url}"))

        page_number = page.next_page

    return records


def load_rest_from_environment() -> list[CorpusRecord]:
    url = os.getenv("ATLAS_TICKETS_API_URL")
    if not url:
        raise IngestionError("Set ATLAS_TICKETS_API_URL before loading REST tickets")

    token = os.getenv("ATLAS_API_TOKEN")
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    with httpx.Client(headers=headers) as client:
        return load_rest_tickets(client, url)