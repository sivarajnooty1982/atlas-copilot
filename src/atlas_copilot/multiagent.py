from __future__ import annotations

import os
from typing import Literal, TypedDict, cast

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from atlas_copilot.ingest.schemas import CorpusRecord
from atlas_copilot.mcp_tools import MCPToolClient


class ApprovalRequest(TypedDict):
    kind: str
    target: str
    summary: str


class SpecialistEvent(TypedDict):
    specialist: Literal["supervisor", "researcher", "resolver", "writer"]
    action: str
    detail: str


class MultiAgentState(TypedDict, total=False):
    question: str
    route: Literal["research", "resolve", "write"]
    researcher_output: str
    resolver_output: str
    draft: str
    pending_write: ApprovalRequest | None
    approval_status: Literal["pending", "approved", "denied"]
    external_writes: list[ApprovalRequest]
    events: list[SpecialistEvent]
    answer: str
    status: Literal["running", "awaiting_approval", "completed", "denied"]


class SupervisorTeam:
    def __init__(
        self,
        records: dict[str, CorpusRecord],
        checkpointer: InMemorySaver | None = None,
    ) -> None:
        self.records = records
        self.checkpointer = checkpointer or InMemorySaver()
        mcp_token = os.environ.get("ATLAS_MCP_TOKEN") or None
        self.mcp = MCPToolClient(records, token=mcp_token)

        builder = StateGraph(MultiAgentState)
        builder.add_node("supervisor", self._supervisor)
        builder.add_node("researcher", self._researcher)
        builder.add_node("resolver", self._resolver)
        builder.add_node("approval_gate", self._approval_gate)
        builder.add_node("apply_write", self._apply_write)
        builder.add_node("writer", self._writer)
        builder.add_node("denied", self._denied)
        builder.add_edge(START, "supervisor")
        builder.add_conditional_edges(
            "supervisor",
            self._route,
            {
                "research": "researcher",
                "resolve": "resolver",
                "write": "resolver",
            },
        )
        builder.add_edge("researcher", "writer")
        builder.add_conditional_edges(
            "resolver",
            self._resolver_next,
            {
                "approval": "approval_gate",
                "writer": "writer",
            },
        )
        builder.add_conditional_edges(
            "approval_gate",
            self._approval_route,
            {
                "apply": "apply_write",
                "deny": "denied",
            },
        )
        builder.add_edge("apply_write", "writer")
        builder.add_edge("writer", END)
        builder.add_edge("denied", END)
        self.graph = builder.compile(checkpointer=self.checkpointer)

    @staticmethod
    def _supervisor(state: MultiAgentState) -> dict[str, object]:
        question = state["question"].lower()
        route: Literal["research", "resolve", "write"]
        if any(word in question for word in ("write", "send", "publish", "update")):
            route = "write"
        elif any(word in question for word in ("ticket", "support")):
            route = "resolve"
        else:
            route = "research"

        event: SpecialistEvent = {
            "specialist": "supervisor",
            "action": "route",
            "detail": f"Routed request to {route} specialist.",
        }
        return {
            "route": route,
            "events": [*state.get("events", []), event],
            "status": "running",
        }

    @staticmethod
    def _route(state: MultiAgentState) -> str:
        return str(state["route"])

    def _researcher(self, state: MultiAgentState) -> dict[str, object]:
        result = self.mcp.knowledge_search(state["question"], token=None)
        matches = result.get("matches", [])
        if not isinstance(matches, list) or not matches:
            output = "No knowledge-base matches found."
        else:
            output = "\n".join(
                f"{match['title']}: {match['text']}"
                for match in matches
                if isinstance(match, dict)
            )
        event: SpecialistEvent = {
            "specialist": "researcher",
            "action": "knowledge_search",
            "detail": output,
        }
        return {
            "researcher_output": output,
            "events": [*state.get("events", []), event],
        }

    def _resolver(self, state: MultiAgentState) -> dict[str, object]:
        question = state["question"]
        lowered = question.lower()

        if state["route"] == "write":
            target = "support-operations"
            if "ticket" in lowered:
                target = "ticket-system"
            pending: ApprovalRequest = {
                "kind": "external_write",
                "target": target,
                "summary": question,
            }
            event: SpecialistEvent = {
                "specialist": "resolver",
                "action": "prepare_external_write",
                "detail": f"Prepared write to {target}; approval required.",
            }
            return {
                "pending_write": pending,
                "approval_status": "pending",
                "resolver_output": f"Prepared external write for {target}.",
                "status": "awaiting_approval",
                "events": [*state.get("events", []), event],
            }

        result = self.mcp.ticket_lookup(state["question"], token=None)
        ticket_matches = result.get("tickets", [])
        if isinstance(ticket_matches, list):
            for ticket in ticket_matches:
                if isinstance(ticket, dict):
                    output = (
                        f"{ticket.get('ticket_id')} | {ticket.get('title')}: "
                        f"{ticket.get('content')}"
                    )
                    ticket_match_event: SpecialistEvent = {
                        "specialist": "resolver",
                        "action": "ticket_lookup",
                        "detail": output,
                    }
                    return {
                        "resolver_output": output,
                        "events": [*state.get("events", []), ticket_match_event],
                    }

        matches = [
            record for record in self.records.values() if record.kind == "ticket"
        ]
        for record in matches:
            if record.record_id.lower().replace("ticket:", "") in lowered:
                output = f"{record.record_id} | {record.title}: {record.content}"
                match_event: SpecialistEvent = {
                    "specialist": "resolver",
                    "action": "ticket_lookup",
                    "detail": output,
                }
                return {
                    "resolver_output": output,
                    "events": [*state.get("events", []), match_event],
                }

        output = "No matching ticket found."
        no_match_event: SpecialistEvent = {
            "specialist": "resolver",
            "action": "ticket_lookup",
            "detail": output,
        }
        return {
            "resolver_output": output,
            "events": [*state.get("events", []), no_match_event],
        }

    @staticmethod
    def _resolver_next(state: MultiAgentState) -> str:
        if state["route"] == "write":
            return "approval"
        return "writer"

    @staticmethod
    def _approval_gate(state: MultiAgentState) -> dict[str, object]:
        pending = state.get("pending_write")
        if pending is None:
            return {"approval_status": "denied", "status": "denied"}
        decision = interrupt(
            {
                "kind": "approval_required",
                "write": pending,
                "question": state["question"],
            }
        )
        approved = isinstance(decision, dict) and decision.get("approved") is True
        if approved:
            return {"approval_status": "approved", "status": "running"}
        return {"approval_status": "denied", "status": "denied"}

    @staticmethod
    def _approval_route(state: MultiAgentState) -> str:
        return "apply" if state.get("approval_status") == "approved" else "deny"

    @staticmethod
    def _apply_write(state: MultiAgentState) -> dict[str, object]:
        pending = state.get("pending_write")
        if pending is None:
            return {"approval_status": "denied", "status": "denied"}
        event: SpecialistEvent = {
            "specialist": "resolver",
            "action": "external_write_applied",
            "detail": f"Approved write applied to {pending['target']}.",
        }
        return {
            "external_writes": [*state.get("external_writes", []), pending],
            "resolver_output": f"Approved write completed for {pending['target']}.",
            "status": "running",
            "events": [*state.get("events", []), event],
        }

    @staticmethod
    def _writer(state: MultiAgentState) -> dict[str, object]:
        evidence = (
            state.get("researcher_output")
            or state.get("resolver_output")
            or "No specialist evidence was produced."
        )
        draft = f"Atlas Copilot result:\n{evidence}"
        event: SpecialistEvent = {
            "specialist": "writer",
            "action": "draft_response",
            "detail": "Formatted the specialist evidence into a final response.",
        }
        return {
            "draft": draft,
            "answer": draft,
            "status": "completed",
            "events": [*state.get("events", []), event],
        }

    @staticmethod
    def _denied(state: MultiAgentState) -> dict[str, object]:
        event: SpecialistEvent = {
            "specialist": "resolver",
            "action": "external_write_denied",
            "detail": "The proposed external write was denied; no write occurred.",
        }
        return {
            "answer": "External write denied. No external action was performed.",
            "status": "denied",
            "events": [*state.get("events", []), event],
        }

    def _config(self, session_id: str) -> RunnableConfig:
        return cast(RunnableConfig, {"configurable": {"thread_id": session_id}})

    def invoke(
        self,
        question: str,
        session_id: str,
    ) -> tuple[MultiAgentState, list[object]]:
        initial = cast(
            MultiAgentState,
            {
                "question": question,
                "events": [],
                "external_writes": [],
                "approval_status": "pending",
                "status": "running",
                "pending_write": None,
            },
        )
        config = self._config(session_id)
        result = self.graph.invoke(initial, config)
        interrupts = self.graph.get_state(config).interrupts
        return cast(MultiAgentState, result), list(interrupts)

    def resume(
        self,
        session_id: str,
        approved: bool,
    ) -> MultiAgentState:
        config = self._config(session_id)
        result = self.graph.invoke(
            Command(resume={"approved": approved}),
            config,
        )
        return cast(MultiAgentState, result)

    def get_state(self, session_id: str) -> MultiAgentState:
        config = self._config(session_id)
        snapshot = self.graph.get_state(config)
        return cast(MultiAgentState, snapshot.values)
