from langgraph.checkpoint.memory import InMemorySaver

from atlas_copilot.ingest.schemas import CorpusRecord
from atlas_copilot.langgraph_agent import LangGraphAgent


def _records() -> dict[str, CorpusRecord]:
    return {
        "document:reset": CorpusRecord(
            record_id="document:reset",
            kind="document",
            title="Password reset",
            content="Reset links expire after 15 minutes.",
            source="wiki/security",
        ),
    }


def test_langgraph_agent_runs_explicit_graph_and_checkpoints() -> None:
    checkpointer = InMemorySaver()
    agent = LangGraphAgent(_records(), checkpointer)

    state = agent.invoke("What is 12 + 3?", "thread-1")

    assert state["status"] == "completed"
    assert state["answer"] == "Calculation result: 15"
    assert len(state["steps"]) == 1
    assert checkpointer.get({"configurable": {"thread_id": "thread-1"}}) is not None


def test_langgraph_retry_route_and_retry_limit() -> None:
    agent = LangGraphAgent(_records())

    assert (
        agent._after_execute(
            {"status": "retrying", "action": "unknown", "action_input": "x"}
        )
        == "retry"
    )
    assert agent._retry({"retries": 2, "question": "retry"}) == {
        "status": "retry_exhausted",
        "retries": 3,
    }
