from __future__ import annotations

import os
from collections import defaultdict, deque
from collections.abc import AsyncIterator, Iterable

from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompt_values import PromptValue
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import RunnableLambda, RunnablePassthrough

from atlas_copilot.ingest.schemas import CorpusRecord
from atlas_copilot.rag import (
    AskResponse,
    HybridRetriever,
    SourceCitation,
)


class ConversationMemory:
    def __init__(self, max_turns: int = 6) -> None:
        if max_turns < 1:
            raise ValueError("max_turns must be at least 1")
        self.max_turns = max_turns
        self._turns: dict[str, deque[tuple[str, str]]] = defaultdict(
            lambda: deque(maxlen=max_turns)
        )

    def history(self, session_id: str) -> str:
        return "\n".join(
            f"User: {question}\nAssistant: {answer}"
            for question, answer in self._turns[session_id]
        )

    def remember(self, session_id: str, question: str, answer: str) -> None:
        self._turns[session_id].append((question, answer))


class LangChainAtlasRag:
    def __init__(
        self,
        records: dict[str, CorpusRecord],
        memory: ConversationMemory | None = None,
        allowed_sources: Iterable[str] | None = None,
    ) -> None:
        if allowed_sources is None:
            filtered_records = records
        else:
            allowed = set(allowed_sources)
            filtered_records = {
                record_id: record
                for record_id, record in records.items()
                if record.source in allowed
            }

        self.retriever = HybridRetriever(filtered_records)
        self.memory = memory or ConversationMemory()

        prompt = ChatPromptTemplate.from_messages(
            [
                (
                    "system",
                    "Answer only from the evidence. Use the conversation history "
                    "only to resolve references. If evidence is missing, say that "
                    "the knowledge corpus has no answer.",
                ),
                (
                    "human",
                    "Conversation history:\n{history}\n\n"
                    "Evidence:\n{evidence}\n\nQuestion: {question}",
                ),
            ]
        )

        model = RunnableLambda(self._answer_from_prompt)
        self._chain = (
            RunnablePassthrough.assign(
                evidence=RunnableLambda(self._retrieve_evidence),
                history=RunnableLambda(self._retrieve_history),
            )
            | prompt
            | model
            | StrOutputParser()
        )

    def _retrieve_history(self, values: dict[str, object]) -> str:
        return self.memory.history(str(values.get("session_id", "default")))

    def _retrieve_evidence(self, values: dict[str, object]) -> str:
        question = str(values["question"])
        passages = self.retriever.retrieve(question)
        if not passages:
            return "No relevant evidence found."
        return "\n\n".join(
            f"[{index}] {passage.title}: {passage.text}"
            for index, passage in enumerate(passages, start=1)
        )

    def _answer_from_prompt(self, prompt_value: PromptValue) -> str:
        human_message = prompt_value.to_messages()[-1].content
        text = str(human_message)
        evidence_marker = "Evidence:\n"
        question_marker = "\n\nQuestion: "
        evidence_start = text.find(evidence_marker)
        question_start = text.find(question_marker)
        if evidence_start < 0 or question_start < 0:
            return "I could not find an answer in the ingested knowledge corpus."

        evidence = text[evidence_start + len(evidence_marker) : question_start].strip()
        if evidence == "No relevant evidence found.":
            return "I could not find an answer in the ingested knowledge corpus."

        return f"Based on the ingested sources:\n{evidence}"

    def answer(self, question: str, session_id: str = "default") -> AskResponse:
        result = self._chain.invoke({"question": question, "session_id": session_id})
        citations = self._citations(question)
        response = AskResponse(answer=str(result), citations=citations)
        self.memory.remember(session_id, question, response.answer)
        return response

    async def astream_answer(
        self,
        question: str,
        session_id: str = "default",
    ) -> AsyncIterator[str]:
        response = await self._chain.ainvoke(
            {"question": question, "session_id": session_id}
        )
        text = str(response)
        words = text.split()
        for index, word in enumerate(words):
            yield word if index == 0 else f" {word}"

        self.memory.remember(session_id, question, text)

    def _citations(self, question: str) -> list[SourceCitation]:
        passages = self.retriever.retrieve(question)
        return [
            SourceCitation(
                index=index,
                title=passage.title,
                source=passage.source,
                excerpt=passage.text,
            )
            for index, passage in enumerate(passages, start=1)
        ]

    @staticmethod
    def tracing_enabled() -> bool:
        return bool(os.getenv("LANGCHAIN_TRACING_V2") or os.getenv("LANGSMITH_TRACING"))
