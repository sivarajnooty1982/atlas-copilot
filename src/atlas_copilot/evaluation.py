from __future__ import annotations

from dataclasses import dataclass

from atlas_copilot.agent import BoundedReActAgent
from atlas_copilot.ingest.schemas import CorpusRecord


@dataclass(frozen=True, slots=True)
class TrajectoryCase:
    case_id: str
    question: str
    expected_action: str
    required_answer_part: str


def build_trajectory_cases(records: dict[str, CorpusRecord]) -> list[TrajectoryCase]:
    cases: list[TrajectoryCase] = []
    for index in range(1, 11):
        cases.append(
            TrajectoryCase(
                f"K-{index:02d}",
                f"How long do reset links last? case {index}",
                "knowledge_search",
                "15 minutes",
            )
        )
    for index in range(1, 11):
        cases.append(
            TrajectoryCase(
                f"T-{index:02d}",
                f"Look up ticket T-{100 + index}",
                "ticket_lookup",
                "Ticket lookup result",
            )
        )
    for index in range(1, 11):
        cases.append(
            TrajectoryCase(
                f"C-{index:02d}",
                f"Calculate {(index + 2)} + {index}",
                "calculator",
                str((index + 2) + index),
            )
        )
    del records
    return cases


@dataclass(frozen=True, slots=True)
class EvaluationSummary:
    total: int
    passed: int
    failed: int
    pass_rate: float
    average_steps: float
    average_cost: float


def evaluate_trajectories(records: dict[str, CorpusRecord]) -> EvaluationSummary:
    agent = BoundedReActAgent(records)
    cases = build_trajectory_cases(records)
    passed = 0
    total_steps = 0
    total_cost = 0.0

    for case in cases:
        response = agent.run(case.question, max_steps=6, max_cost=0.01)
        route_ok = (
            bool(response.steps) and response.steps[0].action == case.expected_action
        )
        answer_ok = case.required_answer_part.lower() in response.answer.lower()
        if route_ok and answer_ok:
            passed += 1
        total_steps += len(response.steps)
        total_cost += response.steps[-1].estimated_cost if response.steps else 0.0

    total = len(cases)
    failed = total - passed
    return EvaluationSummary(
        total=total,
        passed=passed,
        failed=failed,
        pass_rate=round(passed / total, 4) if total else 0.0,
        average_steps=round(total_steps / total, 4) if total else 0.0,
        average_cost=round(total_cost / total, 6) if total else 0.0,
    )
