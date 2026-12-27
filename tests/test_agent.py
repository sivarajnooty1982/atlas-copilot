from atlas_copilot.agent import BoundedReActAgent, SafeCalculator
from atlas_copilot.ingest.schemas import CorpusRecord


def _records() -> dict[str, CorpusRecord]:
    return {
        "document:reset": CorpusRecord(
            record_id="document:reset",
            kind="document",
            title="Password reset",
            content="Reset links expire after 15 minutes.",
            source="wiki/security",
        ),
        "ticket:T-101": CorpusRecord(
            record_id="ticket:T-101",
            kind="ticket",
            title="Reset link expired",
            content="The customer cannot sign in.",
            source="csv:tickets.csv",
        ),
    }


def test_calculator_rejects_code_and_supports_arithmetic() -> None:
    calculator = SafeCalculator()

    assert calculator.calculate("(12 + 3) * 2") == "30"
    assert calculator.calculate("__import__('os')") == (
        "Calculation error: only numbers and basic arithmetic operators are allowed"
    )


def test_agent_lookup_uses_ticket_tool() -> None:
    response = BoundedReActAgent(_records()).run("Look up ticket T-101")

    assert response.status == "completed"
    assert response.steps[0].action == "ticket_lookup"
    assert "T-101" in response.answer


def test_agent_searches_knowledge_base() -> None:
    response = BoundedReActAgent(_records()).run("How long do reset links last?")

    assert response.status == "completed"
    assert response.steps[0].action == "knowledge_search"
    assert "15 minutes" in response.answer


def test_agent_enforces_cost_guard() -> None:
    response = BoundedReActAgent(_records(), step_cost=0.006).run(
        "How long do reset links last?",
        max_cost=0.005,
    )

    assert response.status == "cost_guard"
    assert response.steps[-1].action == "terminate"
