from __future__ import annotations

import json
from pathlib import Path

from atlas_copilot.ingest.schemas import CorpusRecord
from atlas_copilot.rag import EvaluationExample, evaluate_retrieval

DEMO_RECORDS = {
    "document:password-reset": CorpusRecord(
        record_id="document:password-reset",
        kind="document",
        title="Password reset",
        content="Reset links expire after 15 minutes.",
        source="wiki/security",
    ),
    "document:setup": CorpusRecord(
        record_id="document:setup",
        kind="document",
        title="Atlas setup",
        content="Restart the Atlas service after changing the configuration.",
        source="wiki/setup",
    ),
}


EVALUATION_SET = [
    EvaluationExample(
        question="How long do reset links last?",
        relevant_record_ids=("document:password-reset",),
        answer_terms=("15", "minutes"),
    ),
    EvaluationExample(
        question="How do I restart the Atlas service?",
        relevant_record_ids=("document:setup",),
        answer_terms=("restart", "service"),
    ),
]


def write_report(records: dict[str, CorpusRecord], output: Path) -> dict[str, object]:
    report = evaluate_retrieval(records, EVALUATION_SET)
    payload: dict[str, object] = {
        "baseline": {
            "faithfulness": report.baseline.faithfulness,
            "context_precision": report.baseline.context_precision,
            "context_recall": report.baseline.context_recall,
            "answer_relevance": report.baseline.answer_relevance,
        },
        "rag_v2": {
            "faithfulness": report.rag_v2.faithfulness,
            "context_precision": report.rag_v2.context_precision,
            "context_recall": report.rag_v2.context_recall,
            "answer_relevance": report.rag_v2.answer_relevance,
        },
        "lift": report.lift(),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return payload


if __name__ == "__main__":
    print(
        json.dumps(
            write_report(DEMO_RECORDS, Path("reports/rag_v2_evaluation.json")),
            indent=2,
        )
    )
