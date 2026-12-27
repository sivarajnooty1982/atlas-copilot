from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from math import log

from pydantic import BaseModel, Field

from atlas_copilot.ingest.schemas import CorpusRecord


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2_000)
    allowed_sources: list[str] | None = None
    session_id: str = Field(default="default", min_length=1, max_length=128)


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
        part.strip() for part in re.split(r"\n\s*\n", record.content) if part.strip()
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
    """Version 1: deterministic lexical retrieval with title weighting."""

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


_STOP_WORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "by",
    "do",
    "for",
    "from",
    "how",
    "in",
    "is",
    "it",
    "of",
    "on",
    "or",
    "that",
    "the",
    "to",
    "was",
    "what",
    "when",
    "where",
    "which",
    "who",
    "why",
    "will",
}


def _terms(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def rewrite_query(question: str) -> str:
    """Create a deterministic keyword-focused query without an external LLM."""

    terms = [term for term in _terms(question) if term not in _STOP_WORDS]
    unique_terms = list(dict.fromkeys(terms))
    return " ".join(unique_terms) if unique_terms else question.strip()


class HybridRetriever:
    """Version 2: query rewriting plus BM25-style and title-phrase retrieval."""

    def __init__(self, records: dict[str, CorpusRecord]) -> None:
        self._passages = [
            passage
            for record in records.values()
            for passage in chunk_record(record)
            if record.kind == "document"
        ]
        self._document_lengths = [
            len(_terms(passage.text)) for passage in self._passages
        ]
        self._average_length = (
            sum(self._document_lengths) / len(self._document_lengths)
            if self._document_lengths
            else 1.0
        )

    def retrieve(self, question: str, limit: int = 3) -> list[Passage]:
        rewritten = rewrite_query(question)
        query_terms = _terms(rewritten)
        if not query_terms:
            return []

        document_frequencies: Counter[str] = Counter()
        document_terms = [_terms(passage.text) for passage in self._passages]
        for terms in document_terms:
            document_frequencies.update(set(terms))

        scored: list[tuple[float, Passage]] = []
        for index, passage in enumerate(self._passages):
            terms = document_terms[index]
            frequencies = Counter(terms)
            score = 0.0
            for term in set(query_terms):
                frequency = frequencies[term]
                if not frequency:
                    continue
                length_norm = 0.25 + 0.75 * (len(terms) / self._average_length)
                inverse_frequency = log(
                    1
                    + (len(self._passages) - document_frequencies[term] + 0.5)
                    / (document_frequencies[term] + 0.5)
                )
                score += inverse_frequency * (
                    2.2 * frequency / (frequency + 1.2 * length_norm)
                )

            title = passage.title.lower()
            if rewritten in title:
                score += 3.0
            score += sum(1.5 for term in set(query_terms) if term in title)
            if score:
                scored.append((score, passage))

        scored.sort(key=lambda item: item[1].record_id)
        scored.sort(key=lambda item: item[0], reverse=True)
        candidates = [passage for _, passage in scored[: max(limit * 3, limit)]]
        return rerank_passages(rewritten, candidates, limit)


def rerank_passages(
    query: str,
    passages: list[Passage],
    limit: int = 3,
) -> list[Passage]:
    """Lightweight reranker based on exact phrase, overlap, and title evidence."""

    query_terms = set(_terms(query))
    reranked: list[tuple[float, Passage]] = []
    for passage in passages:
        text_terms = set(_terms(passage.text))
        title_terms = set(_terms(passage.title))
        overlap = len(query_terms & (text_terms | title_terms))
        coverage = overlap / len(query_terms) if query_terms else 0.0
        phrase_bonus = 2.0 if query.lower() in passage.text.lower() else 0.0
        reranked.append(
            (coverage + 0.5 * len(query_terms & title_terms) + phrase_bonus, passage)
        )
    reranked.sort(key=lambda item: item[1].record_id)
    reranked.sort(key=lambda item: item[0], reverse=True)
    return [passage for _, passage in reranked[:limit]]


@dataclass(frozen=True, slots=True)
class EvaluationExample:
    question: str
    relevant_record_ids: tuple[str, ...]
    answer_terms: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class RetrievalMetrics:
    faithfulness: float
    context_precision: float
    context_recall: float
    answer_relevance: float


@dataclass(frozen=True, slots=True)
class EvaluationReport:
    baseline: RetrievalMetrics
    rag_v2: RetrievalMetrics

    def lift(self) -> dict[str, float]:
        return {
            "faithfulness": round(
                self.rag_v2.faithfulness - self.baseline.faithfulness, 4
            ),
            "context_precision": round(
                self.rag_v2.context_precision - self.baseline.context_precision, 4
            ),
            "context_recall": round(
                self.rag_v2.context_recall - self.baseline.context_recall, 4
            ),
            "answer_relevance": round(
                self.rag_v2.answer_relevance - self.baseline.answer_relevance, 4
            ),
        }


def _metric_ratio(numerator: float, denominator: float) -> float:
    return round(numerator / denominator, 4) if denominator else 0.0


def evaluate_retrieval(
    records: dict[str, CorpusRecord],
    examples: list[EvaluationExample],
    *,
    limit: int = 3,
) -> EvaluationReport:
    baseline_retriever = CorpusRetriever(records)
    v2_retriever = HybridRetriever(records)

    totals = {
        "baseline_precision": 0.0,
        "baseline_recall": 0.0,
        "baseline_relevance": 0.0,
        "baseline_faithfulness": 0.0,
        "v2_precision": 0.0,
        "v2_recall": 0.0,
        "v2_relevance": 0.0,
        "v2_faithfulness": 0.0,
    }

    for example in examples:
        relevant = set(example.relevant_record_ids)
        for prefix, passages in (
            ("baseline", baseline_retriever.retrieve(example.question, limit)),
            ("v2", v2_retriever.retrieve(example.question, limit)),
        ):
            retrieved_ids = {passage.record_id for passage in passages}
            precision = (
                len(relevant & retrieved_ids) / len(retrieved_ids)
                if retrieved_ids
                else 0.0
            )
            recall = len(relevant & retrieved_ids) / len(relevant) if relevant else 0.0

            evidence_terms = set(_terms(" ".join(passage.text for passage in passages)))
            answer_terms = set(_terms(" ".join(example.answer_terms)))
            relevance = (
                len(answer_terms & evidence_terms) / len(answer_terms)
                if answer_terms
                else 0.0
            )
            faithfulness = (
                len(answer_terms & evidence_terms) / len(answer_terms)
                if answer_terms
                else recall
            )
            totals[f"{prefix}_precision"] += precision
            totals[f"{prefix}_recall"] += recall
            totals[f"{prefix}_relevance"] += relevance
            totals[f"{prefix}_faithfulness"] += faithfulness

    count = len(examples)
    baseline = RetrievalMetrics(
        faithfulness=_metric_ratio(totals["baseline_faithfulness"], count),
        context_precision=_metric_ratio(totals["baseline_precision"], count),
        context_recall=_metric_ratio(totals["baseline_recall"], count),
        answer_relevance=_metric_ratio(totals["baseline_relevance"], count),
    )
    rag_v2 = RetrievalMetrics(
        faithfulness=_metric_ratio(totals["v2_faithfulness"], count),
        context_precision=_metric_ratio(totals["v2_precision"], count),
        context_recall=_metric_ratio(totals["v2_recall"], count),
        answer_relevance=_metric_ratio(totals["v2_relevance"], count),
    )
    return EvaluationReport(baseline=baseline, rag_v2=rag_v2)


def answer_question(
    question: str,
    records: dict[str, CorpusRecord],
    allowed_sources: list[str] | None = None,
) -> AskResponse:
    if allowed_sources is not None:
        allowed = set(allowed_sources)
        records = {
            record_id: record
            for record_id, record in records.items()
            if record.source in allowed
        }
    passages = HybridRetriever(records).retrieve(question)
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
