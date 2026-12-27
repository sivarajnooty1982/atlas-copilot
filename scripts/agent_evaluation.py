from __future__ import annotations

import json
import sys
from pathlib import Path

from atlas_copilot.evaluation import build_trajectory_cases, evaluate_trajectories
from atlas_copilot.ingest.schemas import CorpusRecord

MINIMUM_PASS_RATE = 0.85


def demo_records() -> dict[str, CorpusRecord]:
    records: dict[str, CorpusRecord] = {
        "document:reset": CorpusRecord(
            record_id="document:reset",
            kind="document",
            title="Password reset",
            content="Reset links expire after 15 minutes.",
            source="wiki/security",
        )
    }
    for index in range(101, 111):
        records[f"ticket:T-{index}"] = CorpusRecord(
            record_id=f"ticket:T-{index}",
            kind="ticket",
            title=f"Support ticket T-{index}",
            content="The customer reported a support issue.",
            source="csv:tickets.csv",
        )
    return records


def main() -> int:
    records = demo_records()
    cases = build_trajectory_cases(records)
    summary = evaluate_trajectories(records)
    report = {
        "case_count": len(cases),
        "pass_rate": summary.pass_rate,
        "minimum_pass_rate": MINIMUM_PASS_RATE,
        "passed": summary.passed,
        "failed": summary.failed,
        "average_steps": summary.average_steps,
        "average_cost": summary.average_cost,
    }
    output = Path("reports/agent_evaluation.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if summary.pass_rate >= MINIMUM_PASS_RATE else 1


if __name__ == "__main__":
    sys.exit(main())
