from __future__ import annotations

import re
from dataclasses import dataclass

from pydantic import BaseModel, Field

from atlas_copilot.ingest.schemas import CorpusRecord


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2_000)


class SourceCitation(BaseModel):
    index: int
    title: str
    source: str
    excerpt: str


class AskResponse(BaseModel):
    answer: str
    citations: list[SourceCitation]


@dataclass(frozen=True, slots=True)
class Passage:
    record_id: str
    title: str
    source: str
    text: str


def chunk_record(record: CorpusRecord, max_chars: int = 700) -> list[Passage]:
    paragraphs = [
        part.strip()
        for part in re.split(r"\n\s*\n", record.content)
        if part.strip()
    ]
    passages: list[Passage] = []
    for paragraph in paragraphs:
        if len(paragraph) <= max_chars:
            passages.append(
                Passage(record.record_id, record.title, record.source, paragraph)
            )
            continue
        for offset in range(0, len(paragraph), max_chars):
            text = paragraph[offset : offset + max_chars].strip()
            if text:
                passages.append(
                    Passage(record.record_id, record.title, record.source, text)
                )
    return passages


class CorpusRetriever:
    def __init__(self, records: dict[str, CorpusRecord]) -> None:
        self._passages = [
            passage
            for record in records.values()
            for passage in chunk_record(record)
            if record.kind == "document"
        ]

    def retrieve(self, question: str, limit: int = 3) -> list[Passage]:
        terms = set(re.findall(r"[a-z0-9]+", question.lower()))
        scored: list[tuple[int, Passage]] = []
        for passage in self._passages:
            words = re.findall(r"[a-z0-9]+", passage.text.lower())
            score = sum(
                2 if term in passage.title.lower() else 1
                for term in terms
                if term in words or term in passage.title.lower()
            )
            if score:
                scored.append((score, passage))
        scored.sort(key=lambda item: item[1].record_id)
        scored.sort(key=lambda item: item[0], reverse=True)
        return [passage for _, passage in scored[:limit]]


def answer_question(question: str, records: dict[str, CorpusRecord]) -> AskResponse:
    passages = CorpusRetriever(records).retrieve(question)
    if not passages:
        return AskResponse(
            answer="I could not find an answer in the ingested knowledge corpus.",
            citations=[],
        )

    citations = [
        SourceCitation(
            index=index,
            title=passage.title,
            source=passage.source,
            excerpt=passage.text,
        )
        for index, passage in enumerate(passages, start=1)
    ]
    evidence = " ".join(
        f"[{citation.index}] {citation.excerpt}" for citation in citations
    )
    return AskResponse(
        answer=f"Based on the ingested sources: {evidence}",
        citations=citations,
    )
