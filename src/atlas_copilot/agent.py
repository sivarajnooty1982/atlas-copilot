from __future__ import annotations

import ast
import operator
import re
from dataclasses import dataclass
from typing import Callable, Iterable

from pydantic import BaseModel, Field

from atlas_copilot.ingest.schemas import CorpusRecord
from atlas_copilot.rag import HybridRetriever


class AgentRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2_000)
    session_id: str = Field(default="default", min_length=1, max_length=128)
    max_steps: int = Field(default=6, ge=1, le=12)
    max_cost: float = Field(default=0.01, ge=0.0, le=1.0)


class AgentStep(BaseModel):
    step: int
    thought: str
    action: str
    action_input: str
    observation: str
    estimated_cost: float


class AgentResponse(BaseModel):
    answer: str
    steps: list[AgentStep]
    status: str


@dataclass(frozen=True, slots=True)
class AgentTool:
    name: str
    description: str
    execute: Callable[[str], str]


_BINARY_OPERATORS: dict[type[ast.operator], Callable[[float, float], float]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
    ast.Mod: operator.mod,
}

_UNARY_OPERATORS: dict[type[ast.unaryop], Callable[[float], float]] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


class SafeCalculator:
    def calculate(self, expression: str) -> str:
        try:
            tree = ast.parse(expression, mode="eval")
            value = self._evaluate(tree.body)
            if isinstance(value, float) and not value.is_integer():
                return str(round(value, 10))
            return str(int(value))
        except (ArithmeticError, SyntaxError, TypeError, ValueError) as exc:
            return f"Calculation error: {exc}"

    def _evaluate(self, node: ast.AST) -> float:
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            value = float(node.value)
            if abs(value) > 1e12:
                raise ValueError("number exceeds calculator limit")
            return value
        if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPERATORS:
            return _UNARY_OPERATORS[type(node.op)](self._evaluate(node.operand))
        if isinstance(node, ast.BinOp) and type(node.op) in _BINARY_OPERATORS:
            left = self._evaluate(node.left)
            right = self._evaluate(node.right)
            if isinstance(node.op, ast.Pow) and abs(left) > 1e6:
                raise ValueError("power exceeds calculator limit")
            return _BINARY_OPERATORS[type(node.op)](left, right)
        raise ValueError("only numbers and basic arithmetic operators are allowed")


class BoundedReActAgent:
    def __init__(
        self,
        records: dict[str, CorpusRecord],
        *,
        step_cost: float = 0.001,
    ) -> None:
        self.records = records
        self.step_cost = step_cost
        calculator = SafeCalculator()

        knowledge = HybridRetriever(records)

        def knowledge_search(query: str) -> str:
            passages = knowledge.retrieve(query, limit=3)
            if not passages:
                return "No knowledge-base matches found."
            return "\n".join(f"{passage.title}: {passage.text}" for passage in passages)

        def ticket_lookup(ticket_id: str) -> str:
            normalized = ticket_id.strip().lower()
            matches = [
                record
                for record in records.values()
                if record.kind == "ticket"
                and (
                    record.record_id.lower() == f"ticket:{normalized}"
                    or normalized in record.record_id.lower()
                    or normalized in record.title.lower()
                )
            ]
            if not matches:
                return f"No ticket found for {ticket_id.strip()}."
            return "\n".join(
                f"{record.record_id} | {record.title}: {record.content}"
                for record in matches[:3]
            )

        self.tools = {
            "knowledge_search": AgentTool(
                "knowledge_search",
                "Search the ingested knowledge base",
                knowledge_search,
            ),
            "ticket_lookup": AgentTool(
                "ticket_lookup",
                "Look up an ingested support ticket",
                ticket_lookup,
            ),
            "calculator": AgentTool(
                "calculator",
                "Evaluate basic arithmetic",
                calculator.calculate,
            ),
        }

    def run(
        self,
        question: str,
        *,
        max_steps: int = 6,
        max_cost: float = 0.01,
    ) -> AgentResponse:
        steps: list[AgentStep] = []
        estimated_cost = 0.0

        for step_number in range(1, max_steps + 1):
            action, action_input = self._choose_action(question, step_number, steps)
            thought = self._thought_for(action, action_input)

            if estimated_cost + self.step_cost > max_cost:
                steps.append(
                    AgentStep(
                        step=step_number,
                        thought=(
                            "Stop because the estimated cost limit would be exceeded."
                        ),
                        action="terminate",
                        action_input="cost_guard",
                        observation="No tool call made.",
                        estimated_cost=estimated_cost,
                    )
                )
                return AgentResponse(
                    answer="Stopped before exceeding the agent cost guard.",
                    steps=steps,
                    status="cost_guard",
                )

            tool = self.tools.get(action)
            if tool is None:
                observation = (
                    f"Unknown tool '{action}'. "
                    f"Available tools: {', '.join(self.tools)}."
                )
            else:
                observation = tool.execute(action_input)

            estimated_cost = round(estimated_cost + self.step_cost, 6)
            steps.append(
                AgentStep(
                    step=step_number,
                    thought=thought,
                    action=action,
                    action_input=action_input,
                    observation=observation,
                    estimated_cost=estimated_cost,
                )
            )

            if action in self.tools:
                answer = self._synthesize(question, action, observation)
                return AgentResponse(answer=answer, steps=steps, status="completed")

        steps.append(
            AgentStep(
                step=max_steps + 1,
                thought="Stop because the step budget was exhausted.",
                action="terminate",
                action_input="step_budget",
                observation="No tool call made.",
                estimated_cost=estimated_cost,
            )
        )
        return AgentResponse(
            answer="Stopped after reaching the agent step budget.",
            steps=steps,
            status="step_budget",
        )

    def _choose_action(
        self,
        question: str,
        step_number: int,
        steps: Iterable[AgentStep],
    ) -> tuple[str, str]:
        del step_number, steps
        lowered = question.lower()

        ticket_match = re.search(r"(?:ticket\s*)?#?([a-z]+[-_]?[0-9]+)", lowered)
        if ticket_match:
            ticket_id = ticket_match.group(1)
            if "ticket" in lowered or "support" in lowered:
                return "ticket_lookup", ticket_id

        expression_match = re.search(
            r"(?:calculate|what is|compute|evaluate)\s+(.+?)\?*$",
            lowered,
        )
        if expression_match:
            expression = re.sub(r"[^0-9+\-*/().%^\s]", "", expression_match.group(1))
            if expression.strip():
                return "calculator", expression

        return "knowledge_search", question

    @staticmethod
    def _thought_for(action: str, action_input: str) -> str:
        if action == "knowledge_search":
            return (
                f"Search the knowledge base for relevant evidence about: {action_input}"
            )
        if action == "ticket_lookup":
            return f"Look up the support ticket identified as {action_input}."
        if action == "calculator":
            return f"Evaluate the requested arithmetic expression: {action_input}"
        return "Terminate without using an unavailable tool."

    @staticmethod
    def _synthesize(question: str, action: str, observation: str) -> str:
        if action == "knowledge_search":
            if observation == "No knowledge-base matches found.":
                return "I could not find an answer in the ingested knowledge corpus."
            return f"Knowledge search result:\n{observation}"
        if action == "ticket_lookup":
            return f"Ticket lookup result:\n{observation}"
        if action == "calculator":
            return f"Calculation result: {observation}"
        return "The agent could not complete the request."
