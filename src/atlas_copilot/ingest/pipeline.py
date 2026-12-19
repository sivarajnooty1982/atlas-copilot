import logging
from collections.abc import Iterable

from atlas_copilot.errors import IngestionError
from atlas_copilot.ingest.schemas import CorpusRecord

logger = logging.getLogger(__name__)


def merge_corpus(*sources: Iterable[CorpusRecord]) -> list[CorpusRecord]:
    merged: list[CorpusRecord] = []
    seen: set[str] = set()

    for source_records in sources:
        for record in source_records:
            if record.record_id in seen:
                logger.warning("Skipping duplicate corpus record %s", record.record_id)
                continue
            seen.add(record.record_id)
            merged.append(record)

    check_corpus_quality(merged)
    return merged


def check_corpus_quality(records: list[CorpusRecord]) -> None:
    if not records:
        raise IngestionError("The normalized corpus is empty")

    ids = [record.record_id for record in records]
    if len(ids) != len(set(ids)):
        raise IngestionError("The normalized corpus contains duplicate record IDs")
    if any(
        not record.title.strip() or not record.content.strip()
        for record in records
    ):
        raise IngestionError("The normalized corpus contains blank content")