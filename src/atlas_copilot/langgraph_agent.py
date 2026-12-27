from __future__ import annotations

from typing import AsyncIterator, Literal, TypedDict, cast

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph

from atlas_copilot.agent import AgentStep, BoundedReActAgent
from atlas_copilot.ingest.schemas import CorpusRecord


class GraphAgentState(TypedDict, total=False):
    question: str
    action: str
    action_input: str
    thought: str
    observation: str
    retries: int
    step: int
    estimated_cost: float
    max_steps: int
    max_cost: float
    status: Literal[
        "running",
        "completed",
        "retrying",
        "retry_exhausted",
        "step_budget",
        "cost_guard",
    ]
    answer: str
    steps: list[AgentStep]


class LangGraphAgent:
    def __init__(
        self,
        records: dict[str, CorpusRecord],
        checkpointer: InMemorySaver | None = None,
        *,
        step_cost: float = 0.001,
    ) -> None:
        self.agent = BoundedReActAgent(records, step_cost=step_cost)
        self.checkpointer = checkpointer or InMemorySaver()

        builder = StateGraph(GraphAgentState)
        builder.add_node("plan", self._plan)
        builder.add_node("execute", self._execute)
        builder.add_node("retry", self._retry)
        builder.add_node("finalize", self._finalize)
        builder.add_edge(START, "plan")
        builder.add_edge("plan", "execute")
        builder.add_conditional_edges(
            "execute",
            self._after_execute,
            {
                "retry": "retry",
                "finalize": "finalize",
                "guard": "finalize",
            },
        )
        builder.add_edge("retry", "execute")
        builder.add_edge("finalize", END)
        self.graph = builder.compile(checkpointer=self.checkpointer)

    def _plan(self, state: GraphAgentState) -> dict[str, object]:
        step = int(state.get("step", 0)) + 1
        action, action_input = self.agent._choose_action(
            state["question"],
            step,
            state.get("steps", []),
        )
        return {
            "step": step,
            "action": action,
            "action_input": action_input,
            "thought": self.agent._thought_for(action, action_input),
            "status": "running",
        }

    def _execute(self, state: GraphAgentState) -> dict[str, object]:
        step = int(state["step"])
        action = state["action"]
        action_input = state["action_input"]
        cost = round(float(state.get("estimated_cost", 0.0)) + self.agent.step_cost, 6)

        tool = self.agent.tools.get(action)
        if tool is None:
            observation = (
                f"Unknown tool '{action}'. "
                f"Available tools: {', '.join(self.agent.tools)}."
            )
        else:
            observation = tool.execute(action_input)

        trace = AgentStep(
            step=step,
            thought=str(state["thought"]),
            action=action,
            action_input=action_input,
            observation=observation,
            estimated_cost=cost,
        )
        steps = [*state.get("steps", []), trace]
        status = "completed" if tool is not None else "retrying"
        if tool is not None and (
            observation.startswith("No knowledge-base matches")
            or observation.startswith("No ticket found")
            or observation.startswith("Calculation error")
        ):
            status = "retrying"

        if cost > float(state["max_cost"]):
            status = "cost_guard"
        elif step >= int(state["max_steps"]):
            status = "step_budget"

        return {
            "observation": observation,
            "estimated_cost": cost,
            "steps": steps,
            "status": status,
        }

    def _after_execute(self, state: GraphAgentState) -> str:
        status = state.get("status", "running")
        if status in ("cost_guard", "step_budget"):
            return "guard"
        if status == "retrying":
            return "retry"
        return "finalize"

    def _retry(self, state: GraphAgentState) -> dict[str, object]:
        retries = int(state.get("retries", 0)) + 1
        if retries > 2:
            return {"status": "retry_exhausted", "retries": retries}
        return {
            "status": "retrying",
            "retries": retries,
            "action": "knowledge_search",
            "action_input": state["question"],
            "thought": "The previous tool step failed; retry with knowledge search.",
        }

    def _finalize(self, state: GraphAgentState) -> dict[str, object]:
        status = str(state.get("status", "completed"))
        if status == "cost_guard":
            answer = "Stopped before exceeding the agent cost guard."
        elif status == "step_budget":
            answer = "Stopped after reaching the agent step budget."
        elif status == "retry_exhausted":
            answer = "Stopped after retry attempts were exhausted."
        else:
            answer = self.agent._synthesize(
                state["question"],
                state["action"],
                state["observation"],
            )
            status = "completed"
        return {"answer": answer, "status": status}

    def invoke(
        self,
        question: str,
        session_id: str,
        *,
        max_steps: int = 6,
        max_cost: float = 0.01,
    ) -> GraphAgentState:
        config = cast(RunnableConfig, {"configurable": {"thread_id": session_id}})
        initial = cast(
            GraphAgentState,
            {
                "question": question,
                "retries": 0,
                "step": 0,
                "estimated_cost": 0.0,
                "max_steps": max_steps,
                "max_cost": max_cost,
                "status": "running",
                "steps": [],
            },
        )
        result = self.graph.invoke(initial, config)
        return cast(GraphAgentState, result)

    async def astream(
        self,
        question: str,
        session_id: str,
        *,
        max_steps: int = 6,
        max_cost: float = 0.01,
    ) -> AsyncIterator[dict[str, object]]:
        config = cast(RunnableConfig, {"configurable": {"thread_id": session_id}})
        initial = cast(
            GraphAgentState,
            {
                "question": question,
                "retries": 0,
                "step": 0,
                "estimated_cost": 0.0,
                "max_steps": max_steps,
                "max_cost": max_cost,
                "status": "running",
                "steps": [],
            },
        )
        async for event in self.graph.astream(
            initial,
            config,
            stream_mode="updates",
        ):
            yield cast(dict[str, object], event)

    def resume(
        self,
        session_id: str,
        question: str,
        *,
        max_steps: int = 6,
        max_cost: float = 0.01,
    ) -> GraphAgentState:
        config = cast(RunnableConfig, {"configurable": {"thread_id": session_id}})
        snapshot = self.checkpointer.get(config)
        if snapshot is None:
            return self.invoke(
                question,
                session_id,
                max_steps=max_steps,
                max_cost=max_cost,
            )

        return cast(GraphAgentState, self.graph.invoke(None, config))

    def get_state(self, session_id: str) -> GraphAgentState:
        config = cast(RunnableConfig, {"configurable": {"thread_id": session_id}})
        snapshot = self.checkpointer.get(config)
        if snapshot is None:
            return cast(GraphAgentState, {})
        if isinstance(snapshot, dict):
            channel_values = snapshot.get("channel_values")
            if isinstance(channel_values, dict):
                return cast(GraphAgentState, channel_values)
        return cast(GraphAgentState, {})
