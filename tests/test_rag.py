from atlas_copilot.ingest.schemas import CorpusRecord
from atlas_copilot.langchain_rag import ConversationMemory, LangChainAtlasRag
from atlas_copilot.rag import (
    EvaluationExample,
    HybridRetriever,
    evaluate_retrieval,
    rewrite_query,
)


def _records() -> dict[str, CorpusRecord]:
    return {
        "document:reset": CorpusRecord(
            record_id="document:reset",
            kind="document",
            title="Password reset",
            content="Reset links expire after 15 minutes.",
            source="wiki/security",
        ),
        "document:payroll": CorpusRecord(
            record_id="document:payroll",
            kind="document",
            title="Payroll policy",
            content="Payroll is processed on the last Friday of each month.",
            source="wiki/payroll",
        ),
    }


def test_query_rewrite_removes_stop_words() -> None:
    assert rewrite_query("How long do reset links last?") == "long reset links last"


def test_hybrid_retriever_returns_relevant_passage() -> None:
    passages = HybridRetriever(_records()).retrieve("How long do reset links last?")

    assert passages
    assert passages[0].record_id == "document:reset"


def test_langchain_rag_preserves_memory_per_session() -> None:
    memory = ConversationMemory(max_turns=2)
    chain = LangChainAtlasRag(_records(), memory=memory)

    chain.answer("How long do reset links last?", "session-a")

    assert "reset links" in memory.history("session-a")
    assert memory.history("session-b") == ""


def test_evaluation_report_calculates_v2_lift() -> None:
    report = evaluate_retrieval(
        _records(),
        [
            EvaluationExample(
                question="How long do reset links last?",
                relevant_record_ids=("document:reset",),
                answer_terms=("15", "minutes"),
            )
        ],
    )

    assert 0.0 <= report.baseline.context_precision <= 1.0
    assert 0.0 <= report.rag_v2.context_precision <= 1.0
    assert set(report.lift()) == {
        "faithfulness",
        "context_precision",
        "context_recall",
        "answer_relevance",
    }
