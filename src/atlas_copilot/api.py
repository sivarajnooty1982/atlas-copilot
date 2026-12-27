from __future__ import annotations

import asyncio
import json
import os
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from functools import partial
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import BaseModel, ConfigDict, Field, model_validator

from atlas_copilot.agent import AgentRequest, BoundedReActAgent
from atlas_copilot.errors import IngestionError
from atlas_copilot.evaluation import evaluate_trajectories
from atlas_copilot.guardrails import Guardrails
from atlas_copilot.ingest import (
    CorpusRecord,
    load_csv_tickets,
    load_markdown,
    load_rest_from_environment,
    merge_corpus,
)
from atlas_copilot.langchain_rag import ConversationMemory, LangChainAtlasRag
from atlas_copilot.langgraph_agent import LangGraphAgent
from atlas_copilot.multiagent import SupervisorTeam
from atlas_copilot.observability import AgentObservation, ObservabilityStore
from atlas_copilot.rag import AskRequest, AskResponse
from atlas_copilot.summarization import (
    CostLimitExceeded,
    OpenAICompatibleProvider,
    RequestTelemetry,
    SummarizationError,
    Summarizer,
    SummarizerConfig,
    TicketForSummary,
    TicketSummary,
)
from atlas_copilot.telemetry import TelemetryStore


class HealthResponse(BaseModel):
    status: str = "ok"


class IngestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    markdown_paths: list[Path] = Field(default_factory=list)
    csv_paths: list[Path] = Field(default_factory=list)
    include_rest: bool = False

    @model_validator(mode="after")
    def require_source(self) -> IngestRequest:
        if not (self.markdown_paths or self.csv_paths or self.include_rest):
            raise ValueError("at least one ingestion source is required")
        return self


class IngestResponse(BaseModel):
    ingested: int
    total_documents: int


class GuardrailRequest(BaseModel):
    text: str = Field(min_length=1, max_length=20_000)


class TeamApprovalRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=128)
    approved: bool


class DocumentsResponse(BaseModel):
    items: list[CorpusRecord]
    total: int
    offset: int
    limit: int


def create_app(
    *,
    max_concurrency: int = 5,
    data_dir: Path | None = None,
    summarizer: Summarizer | None = None,
    telemetry_store: TelemetryStore | None = None,
    telemetry_path: Path | None = None,
) -> FastAPI:
    if max_concurrency < 1:
        raise ValueError("max_concurrency must be at least 1")
    source_root = (
        data_dir or Path(os.environ.get("ATLAS_DATA_DIR", "/data"))
    ).resolve()
    active_summarizer = summarizer or Summarizer(
        OpenAICompatibleProvider.from_environment(),
        SummarizerConfig.from_environment(),
    )
    active_telemetry_store = telemetry_store or TelemetryStore(
        telemetry_path
        or Path(
            os.environ.get(
                "ATLAS_TELEMETRY_DB",
                str(source_root / "telemetry.sqlite3"),
            )
        )
    )

    def resolve_source(path: Path) -> Path:
        resolved = (
            (source_root / path).resolve() if not path.is_absolute() else path.resolve()
        )
        if not resolved.is_relative_to(source_root):
            raise HTTPException(
                status_code=422,
                detail="ingestion paths must stay inside ATLAS_DATA_DIR",
            )
        return resolved

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        application.state.documents = {}
        application.state.documents_lock = asyncio.Lock()
        application.state.ingest_semaphore = asyncio.Semaphore(max_concurrency)
        application.state.conversation_memory = ConversationMemory()
        application.state.agent_checkpointer = InMemorySaver()
        application.state.multiagent_checkpointer = InMemorySaver()
        application.state.guardrails = Guardrails()
        application.state.observability = ObservabilityStore()
        application.state.summarizer = active_summarizer
        application.state.telemetry_store = active_telemetry_store
        yield

    app = FastAPI(
        title="Atlas Copilot API",
        description="Async service for ingesting and browsing the Atlas corpus.",
        version="0.1.0",
        lifespan=lifespan,
    )

    allowed_origins = [
        origin.strip()
        for origin in os.getenv("ATLAS_CORS_ORIGINS", "http://localhost:5173").split(
            ","
        )
        if origin.strip()
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health", response_model=HealthResponse, tags=["health"])
    async def health() -> HealthResponse:
        return HealthResponse()

    @app.get("/metrics", tags=["observability"])
    async def metrics(request: Request) -> dict[str, object]:
        store: ObservabilityStore = request.app.state.observability
        telemetry_store: TelemetryStore = request.app.state.telemetry_store
        records = await telemetry_store.list_records()
        model_cost = round(sum(record.cost_usd for record in records), 6)
        model_tokens = sum(
            record.input_tokens + record.output_tokens for record in records
        )
        return {
            "agent": store.summary(),
            "model": {
                "requests": len(records),
                "input_output_tokens": model_tokens,
                "cost_usd": model_cost,
            },
        }

    @app.get("/evaluations", tags=["observability"])
    async def evaluations(request: Request) -> dict[str, object]:
        documents: dict[str, CorpusRecord] = request.app.state.documents
        summary = evaluate_trajectories(documents)
        return {
            "total": summary.total,
            "passed": summary.passed,
            "failed": summary.failed,
            "pass_rate": summary.pass_rate,
            "average_steps": summary.average_steps,
            "average_cost": summary.average_cost,
        }

    @app.post("/guardrails/check", tags=["guardrails"])
    async def guardrails_check(
        payload: GuardrailRequest,
        request: Request,
    ) -> dict[str, object]:
        guardrails: Guardrails = request.app.state.guardrails
        result = guardrails.apply_input(payload.text)
        return {
            "text": result.text,
            "blocked": result.blocked,
            "pii_redacted": result.pii_redacted,
            "reasons": list(result.reasons),
        }

    @app.post("/ingest", response_model=IngestResponse, tags=["ingestion"])
    async def ingest(
        payload: IngestRequest,
        request: Request,
    ) -> IngestResponse:
        loaders: list[Callable[[], list[CorpusRecord]]] = []
        loaders.extend(
            partial(load_markdown, [resolve_source(path)])
            for path in payload.markdown_paths
        )
        loaders.extend(
            partial(load_csv_tickets, resolve_source(path))
            for path in payload.csv_paths
        )
        if payload.include_rest:
            loaders.append(load_rest_from_environment)

        async def run_limited(
            loader: Callable[[], list[CorpusRecord]],
        ) -> list[CorpusRecord]:
            async with request.app.state.ingest_semaphore:
                return await asyncio.to_thread(loader)

        try:
            batches = await asyncio.gather(*(run_limited(loader) for loader in loaders))
        except IngestionError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

        records = merge_corpus(*batches) if any(batches) else []
        documents: dict[str, CorpusRecord] = request.app.state.documents
        added = 0
        async with request.app.state.documents_lock:
            for record in records:
                if record.record_id not in documents:
                    documents[record.record_id] = record
                    added += 1

            total_documents = len(documents)

        return IngestResponse(ingested=added, total_documents=total_documents)

    @app.get("/documents", response_model=DocumentsResponse, tags=["documents"])
    async def documents(
        request: Request,
        offset: int = Query(default=0, ge=0),
        limit: int = Query(default=20, ge=1, le=100),
    ) -> DocumentsResponse:
        stored: dict[str, CorpusRecord] = request.app.state.documents
        items = sorted(stored.values(), key=lambda record: record.record_id)
        return DocumentsResponse(
            items=items[offset : offset + limit],
            total=len(items),
            offset=offset,
            limit=limit,
        )

    @app.post("/summarize", response_model=TicketSummary, tags=["summarization"])
    async def summarize(
        payload: TicketForSummary,
        request: Request,
        response: Response,
    ) -> TicketSummary:
        service: Summarizer = request.app.state.summarizer
        telemetry = RequestTelemetry(str(uuid4()), service.provider.model)
        summary: TicketSummary | None = None
        failure: SummarizationError | None = None
        try:
            summary = await service.summarize(payload, telemetry)
        except CostLimitExceeded as exc:
            failure = exc
        except SummarizationError as exc:
            failure = exc
        except Exception:
            telemetry.status = "failed"
            telemetry.error = "unexpected summarization failure"
            raise
        finally:
            if telemetry.status == "pending":
                telemetry.status = "failed"
                telemetry.error = "summarization request did not complete"
            await request.app.state.telemetry_store.record(telemetry)

        response.headers["X-Request-ID"] = telemetry.request_id
        if failure is not None:
            status_code = 429 if isinstance(failure, CostLimitExceeded) else 502
            raise HTTPException(
                status_code=status_code,
                detail=str(failure),
            ) from failure
        if summary is None:
            raise HTTPException(status_code=502, detail="summary was not produced")
        return summary

    @app.post("/ask", response_model=AskResponse, tags=["chat"])
    async def ask(payload: AskRequest, request: Request) -> AskResponse:
        guardrails: Guardrails = request.app.state.guardrails
        input_guardrail = guardrails.apply_input(payload.question)
        if input_guardrail.blocked:
            raise HTTPException(
                status_code=422,
                detail="Prompt-injection guardrail blocked the request",
            )
        documents: dict[str, CorpusRecord] = request.app.state.documents
        memory: ConversationMemory = request.app.state.conversation_memory
        chain = LangChainAtlasRag(
            documents,
            memory=memory,
            allowed_sources=payload.allowed_sources,
        )
        response = chain.answer(input_guardrail.text, payload.session_id)
        output_guardrail = guardrails.apply_output(response.answer)
        return AskResponse(
            answer=output_guardrail.text,
            citations=response.citations,
        )

    @app.post("/ask/stream", tags=["chat"])
    async def ask_stream(payload: AskRequest, request: Request) -> StreamingResponse:
        guardrails: Guardrails = request.app.state.guardrails
        input_guardrail = guardrails.apply_input(payload.question)
        if input_guardrail.blocked:
            raise HTTPException(
                status_code=422,
                detail="Prompt-injection guardrail blocked the request",
            )
        documents: dict[str, CorpusRecord] = request.app.state.documents
        memory: ConversationMemory = request.app.state.conversation_memory
        chain = LangChainAtlasRag(
            documents,
            memory=memory,
            allowed_sources=payload.allowed_sources,
        )

        async def events() -> AsyncIterator[str]:
            yield 'event: status\ndata: {"status":"thinking"}\n\n'
            response = chain.answer(input_guardrail.text, payload.session_id)
            if await request.is_disconnected():
                return

            citations_payload = [
                citation.model_dump() for citation in response.citations
            ]
            yield (
                "event: sources\ndata: "
                + json.dumps({"sources": citations_payload})
                + "\n\n"
            )
            yield 'event: status\ndata: {"status":"streaming"}\n\n'
            output_guardrail = guardrails.apply_output(response.answer)
            words = output_guardrail.text.split()
            for index, word in enumerate(words):
                if await request.is_disconnected():
                    return
                token = word if index == 0 else f" {word}"
                yield f"event: token\ndata: {json.dumps({'token': token})}\n\n"
                await asyncio.sleep(0.01)
            yield 'event: done\ndata: {"status":"complete"}\n\n'

        return StreamingResponse(
            events(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.post("/agent/v3/stream", tags=["agent"])
    async def agent_v3_stream(
        payload: AgentRequest,
        request: Request,
    ) -> StreamingResponse:
        documents: dict[str, CorpusRecord] = request.app.state.documents
        checkpointer: InMemorySaver = request.app.state.multiagent_checkpointer
        team = SupervisorTeam(documents, checkpointer)

        async def events() -> AsyncIterator[str]:
            yield 'event: status\ndata: {"status":"thinking"}\n\n'
            state, interrupts = team.invoke(payload.question, payload.session_id)

            for event in state.get("events", []):
                yield ("event: team\ndata: " + json.dumps(dict(event)) + "\n\n")

            if interrupts:
                interrupt_value = getattr(interrupts[0], "value", interrupts[0])
                yield ("event: approval\ndata: " + json.dumps(interrupt_value) + "\n\n")
                yield 'event: done\ndata: {"status":"awaiting_approval"}\n\n'
                return

            yield 'event: status\ndata: {"status":"streaming"}\n\n'
            answer = str(state.get("answer", ""))
            for index, word in enumerate(answer.split()):
                if await request.is_disconnected():
                    return
                token = word if index == 0 else f" {word}"
                yield f"event: token\ndata: {json.dumps({'token': token})}\n\n"
                await asyncio.sleep(0.01)
            yield (
                "event: done\ndata: "
                + json.dumps({"status": state.get("status", "completed")})
                + "\n\n"
            )

        return StreamingResponse(
            events(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.post("/agent/v3/approval", tags=["agent"])
    async def agent_v3_approval(
        payload: TeamApprovalRequest,
        request: Request,
    ) -> dict[str, object]:
        documents: dict[str, CorpusRecord] = request.app.state.documents
        checkpointer: InMemorySaver = request.app.state.multiagent_checkpointer
        team = SupervisorTeam(documents, checkpointer)
        state = team.resume(payload.session_id, approved=payload.approved)
        return {
            "answer": state.get("answer", ""),
            "status": state.get("status", "denied"),
            "approval_status": state.get("approval_status", "denied"),
            "external_writes": state.get("external_writes", []),
            "events": state.get("events", []),
        }

    @app.get("/agent/v3/status/{session_id}", tags=["agent"])
    async def agent_v3_status(
        session_id: str,
        request: Request,
    ) -> dict[str, object]:
        documents: dict[str, CorpusRecord] = request.app.state.documents
        checkpointer: InMemorySaver = request.app.state.multiagent_checkpointer
        team = SupervisorTeam(documents, checkpointer)
        state = team.get_state(session_id)
        return {
            "answer": state.get("answer", ""),
            "status": state.get("status", "running"),
            "approval_status": state.get("approval_status", "pending"),
            "pending_write": state.get("pending_write"),
            "events": state.get("events", []),
        }

    @app.post("/agent/v2/stream", tags=["agent"])
    async def agent_v2_stream(
        payload: AgentRequest,
        request: Request,
    ) -> StreamingResponse:
        documents: dict[str, CorpusRecord] = request.app.state.documents
        checkpointer: InMemorySaver = request.app.state.agent_checkpointer
        agent = LangGraphAgent(documents, checkpointer)

        async def events() -> AsyncIterator[str]:
            yield 'event: status\ndata: {"status":"thinking"}\n\n'
            started = perf_counter()
            async for update in agent.astream(
                payload.question,
                payload.session_id,
                max_steps=payload.max_steps,
                max_cost=payload.max_cost,
            ):
                if await request.is_disconnected():
                    return
                node_name = next(iter(update), "graph")
                node_state = update[node_name]
                if not isinstance(node_state, dict):
                    continue
                serialized_state: dict[str, object] = dict(node_state)
                if "steps" in node_state:
                    raw_steps = node_state["steps"]
                    serialized_state["steps"] = [
                        step.model_dump() if hasattr(step, "model_dump") else step
                        for step in raw_steps
                    ]
                yield (
                    "event: node\ndata: "
                    + json.dumps({"node": node_name, "state": serialized_state})
                    + "\n\n"
                )
                if "steps" in node_state:
                    for step in node_state["steps"]:
                        payload_value = (
                            step.model_dump()
                            if hasattr(step, "model_dump")
                            else dict(step)
                        )
                        yield (
                            "event: trace\ndata: " + json.dumps(payload_value) + "\n\n"
                        )

            state = agent.get_state(payload.session_id)
            elapsed_ms = (perf_counter() - started) * 1000
            observation_store: ObservabilityStore = request.app.state.observability
            answer = str(state.get("answer", ""))
            observation_store.record(
                AgentObservation(
                    latency_ms=elapsed_ms,
                    token_estimate=max(1, len(answer.split())),
                    cost_usd=float(state.get("estimated_cost", 0.0)),
                    status=str(state.get("status", "completed")),
                )
            )
            yield 'event: status\ndata: {"status":"streaming"}\n\n'
            for index, word in enumerate(state["answer"].split()):
                if await request.is_disconnected():
                    return
                token = word if index == 0 else f" {word}"
                yield f"event: token\ndata: {json.dumps({'token': token})}\n\n"
                await asyncio.sleep(0.01)
            yield (
                "event: done\ndata: " + json.dumps({"status": state["status"]}) + "\n\n"
            )

        return StreamingResponse(
            events(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.post("/agent/resume", tags=["agent"])
    async def agent_resume(
        payload: AgentRequest,
        request: Request,
    ) -> dict[str, object]:
        documents: dict[str, CorpusRecord] = request.app.state.documents
        checkpointer: InMemorySaver = request.app.state.agent_checkpointer
        agent = LangGraphAgent(documents, checkpointer)
        state = agent.resume(
            payload.session_id,
            payload.question,
            max_steps=payload.max_steps,
            max_cost=payload.max_cost,
        )
        return {
            "answer": state.get("answer", ""),
            "status": state.get("status", "completed"),
            "steps": [step.model_dump() for step in state.get("steps", [])],
        }

    @app.post("/agent/stream", tags=["agent"])
    async def agent_stream(
        payload: AgentRequest,
        request: Request,
    ) -> StreamingResponse:
        documents: dict[str, CorpusRecord] = request.app.state.documents
        agent = BoundedReActAgent(documents)

        async def events() -> AsyncIterator[str]:
            yield 'event: status\ndata: {"status":"thinking"}\n\n'
            response = agent.run(
                payload.question,
                max_steps=payload.max_steps,
                max_cost=payload.max_cost,
            )

            for step in response.steps:
                if await request.is_disconnected():
                    return
                yield ("event: trace\ndata: " + json.dumps(step.model_dump()) + "\n\n")
                await asyncio.sleep(0.02)

            yield 'event: status\ndata: {"status":"streaming"}\n\n'
            words = response.answer.split()
            for index, word in enumerate(words):
                if await request.is_disconnected():
                    return
                token = word if index == 0 else f" {word}"
                yield f"event: token\ndata: {json.dumps({'token': token})}\n\n"
                await asyncio.sleep(0.01)

            yield (
                "event: done\ndata: " + json.dumps({"status": response.status}) + "\n\n"
            )

        return StreamingResponse(
            events(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.post("/chat/stream", tags=["chat"])
    async def chat_stream(
        payload: TicketForSummary,
        request: Request,
    ) -> StreamingResponse:
        async def events() -> AsyncIterator[str]:
            service: Summarizer = request.app.state.summarizer
            telemetry = RequestTelemetry(str(uuid4()), service.provider.model)
            try:
                yield 'event: status\ndata: {"status":"thinking"}\n\n'
                summary = await service.summarize(payload, telemetry)

                if await request.is_disconnected():
                    return

                yield 'event: status\ndata: {"status":"streaming"}\n\n'
                words = summary.summary.split()
                for index, word in enumerate(words):
                    if await request.is_disconnected():
                        return
                    token = word if index == 0 else f" {word}"
                    yield f"event: token\ndata: {json.dumps({'token': token})}\n\n"
                    await asyncio.sleep(0.035)

                if await request.is_disconnected():
                    return
                done_payload = {
                    "summary": summary.model_dump(),
                    "requestId": telemetry.request_id,
                }
                yield f"event: done\ndata: {json.dumps(done_payload)}\n\n"
            except (CostLimitExceeded, SummarizationError) as exc:
                status_code = 429 if isinstance(exc, CostLimitExceeded) else 502
                error_payload = {"status": status_code, "detail": str(exc)}
                yield f"event: error\ndata: {json.dumps(error_payload)}\n\n"
            except Exception:
                error_payload = {
                    "status": 500,
                    "detail": "The chat stream failed",
                }
                yield f"event: error\ndata: {json.dumps(error_payload)}\n\n"

            finally:
                if telemetry.status == "pending":
                    telemetry.status = "failed"
                    telemetry.error = "chat stream did not complete"
                await request.app.state.telemetry_store.record(telemetry)

        return StreamingResponse(
            events(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    return app


app = create_app()
