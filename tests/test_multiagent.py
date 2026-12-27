from langgraph.checkpoint.memory import InMemorySaver

from atlas_copilot.ingest.schemas import CorpusRecord
from atlas_copilot.multiagent import SupervisorTeam


def _records() -> dict[str, CorpusRecord]:
    return {
        "ticket:T-101": CorpusRecord(
            record_id="ticket:T-101",
            kind="ticket",
            title="Reset link expired",
            content="The customer cannot sign in.",
            source="csv:tickets.csv",
        ),
        "document:reset": CorpusRecord(
            record_id="document:reset",
            kind="document",
            title="Password reset",
            content="Reset links expire after 15 minutes.",
            source="wiki/security",
        ),
    }


def test_supervisor_routes_research_and_writer() -> None:
    team = SupervisorTeam(_records())

    state, interrupts = team.invoke("How long do reset links last?", "research-thread")

    assert state["status"] == "completed"
    assert interrupts == []
    assert [event["specialist"] for event in state["events"]] == [
        "supervisor",
        "researcher",
        "writer",
    ]


def test_approval_gate_requires_external_write_approval() -> None:
    checkpointer = InMemorySaver()
    team = SupervisorTeam(_records(), checkpointer)

    paused, interrupts = team.invoke(
        "Send an update to support operations",
        "write-thread",
    )

    assert paused["status"] == "awaiting_approval"
    assert interrupts
    assert paused["pending_write"] is not None


def test_approved_external_write_is_applied() -> None:
    team = SupervisorTeam(_records())
    team.invoke("Send an update to support operations", "approved-thread")

    state = team.resume("approved-thread", approved=True)

    assert state["status"] == "completed"
    assert len(state["external_writes"]) == 1


def test_denied_external_write_is_not_applied() -> None:
    team = SupervisorTeam(_records())
    team.invoke("Send an update to support operations", "denied-thread")

    state = team.resume("denied-thread", approved=False)

    assert state["status"] == "denied"
    assert state["external_writes"] == []
