import asyncio
import json
from collections.abc import Sequence
from pathlib import Path

import httpx
import pytest

from atlas_copilot.summarization import (
    CostLimitExceeded,
    InvalidModelOutput,
    ModelCompletion,
    ModelProviderError,
    OpenAICompatibleProvider,
    RequestTelemetry,
    Summarizer,
    SummarizerConfig,
    TicketForSummary,
)
from atlas_copilot.telemetry import TelemetryStore


class FakeProvider:
    model = "test-model"

    def __init__(self, outputs: list[str]) -> None:
        self.outputs = outputs
        self.calls = 0

    async def complete(
        self,
        messages: Sequence[dict[str, str]],
        *,
        max_output_tokens: int,
    ) -> ModelCompletion:
        del messages, max_output_tokens
        output = self.outputs[min(self.calls, len(self.outputs) - 1)]
        self.calls += 1
        return ModelCompletion(output, self.model, 100, 40)


def _ticket() -> TicketForSummary:
    return TicketForSummary(
        ticket_id="T-1",
        subject="Cannot sign in",
        description="The password reset link expired.",
    )


def _valid_output() -> str:
    return json.dumps(
        {
            "severity": "medium",
            "category": "authentication",
            "entities": ["password reset link"],
            "summary": "The reset link expired before the customer could sign in.",
        }
    )


def test_summarizer_retries_invalid_json_and_records_usage() -> None:
    provider = FakeProvider(["not json", _valid_output()])
    telemetry = RequestTelemetry("request-1", provider.model)
    summarizer = Summarizer(provider)

    result = asyncio.run(summarizer.summarize(_ticket(), telemetry))

    assert result.severity == "medium"
    assert provider.calls == 2
    assert telemetry.attempts == 2
    assert telemetry.input_tokens == 200
    assert telemetry.output_tokens == 80
    assert telemetry.status == "succeeded"


def test_summarizer_fails_after_retry_limit() -> None:
    provider = FakeProvider(["{}"])
    telemetry = RequestTelemetry("request-2", provider.model)
    summarizer = Summarizer(provider)

    with pytest.raises(InvalidModelOutput):
        asyncio.run(summarizer.summarize(_ticket(), telemetry))

    assert provider.calls == 2
    assert telemetry.status == "failed"
    assert telemetry.error is not None


def test_summarizer_rejects_over_budget_before_provider_call() -> None:
    provider = FakeProvider([_valid_output()])
    telemetry = RequestTelemetry("request-3", provider.model)
    summarizer = Summarizer(
        provider,
        SummarizerConfig(max_cost_usd=0.0000001),
    )

    with pytest.raises(CostLimitExceeded):
        asyncio.run(summarizer.summarize(_ticket(), telemetry))

    assert provider.calls == 0
    assert telemetry.status == "rejected"


def test_telemetry_store_persists_request_events(tmp_path: Path) -> None:
    store = TelemetryStore(tmp_path / "telemetry.sqlite3")
    event = RequestTelemetry("request-4", "test-model")
    event.input_tokens = 100
    event.output_tokens = 40
    event.cost_usd = 0.000039
    event.attempts = 1
    event.status = "succeeded"

    async def round_trip() -> list[RequestTelemetry]:
        await store.record(event)
        return await store.list_records()

    records = asyncio.run(round_trip())

    assert len(records) == 1
    assert records[0].request_id == "request-4"
    assert records[0].input_tokens == 100
    assert records[0].status == "succeeded"


def test_openai_provider_parses_structured_response_and_usage() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/chat/completions"
        assert request.headers["Authorization"] == "Bearer test-key"
        return httpx.Response(
            200,
            json={
                "model": "test-model",
                "choices": [{"message": {"content": _valid_output()}}],
                "usage": {"prompt_tokens": 80, "completion_tokens": 30},
            },
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    provider = OpenAICompatibleProvider(
        api_key="test-key",
        base_url="https://provider.test/v1/",
        model="test-model",
        client=client,
    )

    async def call_provider() -> ModelCompletion:
        try:
            return await provider.complete([], max_output_tokens=64)
        finally:
            await client.aclose()

    completion = asyncio.run(call_provider())

    assert completion.model == "test-model"
    assert completion.input_tokens == 80
    assert completion.output_tokens == 30


def test_openai_provider_maps_timeout_to_provider_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("simulated timeout", request=request)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    provider = OpenAICompatibleProvider(api_key="test-key", client=client)

    async def call_provider() -> None:
        try:
            await provider.complete([], max_output_tokens=64)
        finally:
            await client.aclose()

    with pytest.raises(ModelProviderError, match="provider request failed"):
        asyncio.run(call_provider())