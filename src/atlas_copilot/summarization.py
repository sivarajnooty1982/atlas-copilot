from __future__ import annotations

import json
import math
import os
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Literal, Protocol, cast

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator


class SummarizationError(Exception):
    """A model response could not be safely returned to the caller."""


class ModelProviderError(SummarizationError):
    """The configured model provider could not complete the request."""


class CostLimitExceeded(SummarizationError):
    """The estimated or actual model cost exceeded the per-call budget."""


class InvalidModelOutput(SummarizationError):
    """The model did not return the required summary after bounded retries."""


class TicketForSummary(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    ticket_id: str = Field(min_length=1, max_length=100)
    subject: str = Field(min_length=1, max_length=500)
    description: str = Field(min_length=1, max_length=10_000)


class TicketSummary(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    severity: Literal["low", "medium", "high", "critical"]
    category: str = Field(min_length=1, max_length=80)
    entities: list[str] = Field(max_length=30)
    summary: str = Field(min_length=1, max_length=2_000)

    @field_validator("entities")
    @classmethod
    def require_nonblank_entities(cls, values: list[str]) -> list[str]:
        normalized = [value.strip() for value in values]
        if any(not value for value in normalized):
            raise ValueError("entities must not contain blank values")
        return normalized


@dataclass(frozen=True, slots=True)
class ModelCompletion:
    content: str
    model: str
    input_tokens: int
    output_tokens: int


class LLMProvider(Protocol):
    @property
    def model(self) -> str: ...

    async def complete(
        self,
        messages: Sequence[dict[str, str]],
        *,
        max_output_tokens: int,
    ) -> ModelCompletion: ...


class OpenAICompatibleProvider:
    def __init__(
        self,
        *,
        api_key: str,
        base_url: str = "https://api.openai.com/v1",
        model: str = "gpt-4o-mini",
        timeout_seconds: float = 15.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self._model = model
        self.timeout_seconds = timeout_seconds
        self._client = client

    @property
    def model(self) -> str:
        return self._model

    @classmethod
    def from_environment(cls) -> OpenAICompatibleProvider:
        return cls(
            api_key=os.getenv("OPENAI_API_KEY", ""),
            base_url=os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1"),
            model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
            timeout_seconds=float(os.getenv("LLM_TIMEOUT_SECONDS", "15")),
        )

    async def complete(
        self,
        messages: Sequence[dict[str, str]],
        *,
        max_output_tokens: int,
    ) -> ModelCompletion:
        if not self.api_key:
            raise ModelProviderError("OPENAI_API_KEY is not configured")

        try:
            if self._client is None:
                async with httpx.AsyncClient(
                    timeout=self.timeout_seconds
                ) as client:
                    payload = await self._request(
                        client,
                        messages,
                        max_output_tokens=max_output_tokens,
                    )
            else:
                payload = await self._request(
                    self._client,
                    messages,
                    max_output_tokens=max_output_tokens,
                )
            choices = payload.get("choices")
            if (
                not isinstance(choices, list)
                or not choices
                or not isinstance(choices[0], dict)
            ):
                raise ValueError("provider response has no completion choice")
            message = choices[0].get("message")
            usage = payload.get("usage")
            if not isinstance(message, dict) or not isinstance(usage, dict):
                raise ValueError("provider response has invalid message or usage")
            content = message.get("content")
            input_tokens = usage.get("prompt_tokens")
            output_tokens = usage.get("completion_tokens")
            provider_model = payload.get("model", self.model)
            if (
                not isinstance(content, str)
                or type(input_tokens) is not int
                or type(output_tokens) is not int
                or input_tokens < 0
                or output_tokens < 0
                or not isinstance(provider_model, str)
            ):
                raise ValueError("provider response has invalid content or usage")
            return ModelCompletion(
                content=content,
                model=provider_model,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
            )
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as exc:
            raise ModelProviderError("The model provider request failed") from exc

    async def _request(
        self,
        client: httpx.AsyncClient,
        messages: Sequence[dict[str, str]],
        *,
        max_output_tokens: int,
    ) -> dict[str, object]:
        response = await client.post(
            f"{self.base_url}/chat/completions",
            headers={"Authorization": f"Bearer {self.api_key}"},
            json={
                "model": self.model,
                "messages": list(messages),
                "max_tokens": max_output_tokens,
                "response_format": {"type": "json_object"},
            },
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict):
            raise ValueError("provider response must be a JSON object")
        return cast(dict[str, object], payload)


@dataclass(frozen=True, slots=True)
class SummarizerConfig:
    max_attempts: int = 2
    max_output_tokens: int = 512
    max_cost_usd: float = 0.01
    input_cost_per_million: float = 0.15
    output_cost_per_million: float = 0.60

    def __post_init__(self) -> None:
        if not 1 <= self.max_attempts <= 3:
            raise ValueError("max_attempts must be between 1 and 3")
        if self.max_output_tokens < 1:
            raise ValueError("max_output_tokens must be positive")
        costs = (
            self.max_cost_usd,
            self.input_cost_per_million,
            self.output_cost_per_million,
        )
        if any(not math.isfinite(cost) or cost < 0 for cost in costs):
            raise ValueError("cost settings must be finite and non-negative")
        if self.max_cost_usd == 0:
            raise ValueError("max_cost_usd must be positive")

    @classmethod
    def from_environment(cls) -> SummarizerConfig:
        return cls(
            max_attempts=int(os.getenv("LLM_MAX_ATTEMPTS", "2")),
            max_output_tokens=int(os.getenv("LLM_MAX_OUTPUT_TOKENS", "512")),
            max_cost_usd=float(os.getenv("LLM_MAX_COST_USD", "0.01")),
            input_cost_per_million=float(
                os.getenv("LLM_INPUT_COST_PER_MILLION", "0.15")
            ),
            output_cost_per_million=float(
                os.getenv("LLM_OUTPUT_COST_PER_MILLION", "0.60")
            ),
        )


@dataclass(slots=True)
class RequestTelemetry:
    request_id: str
    model: str
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    input_tokens: int = 0
    output_tokens: int = 0
    estimated_cost_usd: float = 0.0
    cost_usd: float = 0.0
    attempts: int = 0
    status: Literal["pending", "succeeded", "failed", "rejected"] = "pending"
    error: str | None = None


class Summarizer:
    _SYSTEM_PROMPT = (
        "Summarize the support ticket. Return only a JSON object with exactly these "
        "fields: severity (low, medium, high, or critical), category (short string), "
        "entities (array of strings), and summary (concise string). "
        "Do not invent facts."
    )

    def __init__(
        self,
        provider: LLMProvider,
        config: SummarizerConfig | None = None,
    ) -> None:
        self.provider = provider
        self.config = config or SummarizerConfig()

    def _estimate_max_cost(self, messages: Sequence[dict[str, str]]) -> float:
        prompt_bytes = sum(
            len(message["content"].encode("utf-8")) for message in messages
        )
        retry_bytes = self.config.max_attempts * (
            self.config.max_output_tokens * 8 + 256
        )
        input_token_bound = prompt_bytes + retry_bytes
        cost_per_attempt = (
            input_token_bound * self.config.input_cost_per_million
            + self.config.max_output_tokens * self.config.output_cost_per_million
        ) / 1_000_000
        return cost_per_attempt * self.config.max_attempts

    async def summarize(
        self,
        ticket: TicketForSummary,
        telemetry: RequestTelemetry,
    ) -> TicketSummary:
        telemetry.model = self.provider.model
        ticket_json = json.dumps(ticket.model_dump(), ensure_ascii=True)
        messages = [
            {"role": "system", "content": self._SYSTEM_PROMPT},
            {"role": "user", "content": ticket_json},
        ]
        telemetry.estimated_cost_usd = self._estimate_max_cost(messages)
        if telemetry.estimated_cost_usd > self.config.max_cost_usd:
            telemetry.status = "rejected"
            telemetry.error = "estimated cost exceeds the per-request cost cap"
            raise CostLimitExceeded(telemetry.error)

        for attempt in range(self.config.max_attempts):
            telemetry.attempts += 1
            try:
                completion = await self.provider.complete(
                    messages,
                    max_output_tokens=self.config.max_output_tokens,
                )
            except ModelProviderError as exc:
                telemetry.status = "failed"
                telemetry.error = str(exc)
                raise

            telemetry.input_tokens += completion.input_tokens
            telemetry.output_tokens += completion.output_tokens
            telemetry.cost_usd += (
                completion.input_tokens * self.config.input_cost_per_million
                + completion.output_tokens * self.config.output_cost_per_million
            ) / 1_000_000
            telemetry.model = completion.model
            if telemetry.cost_usd > self.config.max_cost_usd:
                telemetry.status = "rejected"
                telemetry.error = "actual cost exceeded the per-request cost cap"
                raise CostLimitExceeded(telemetry.error)

            try:
                summary = TicketSummary.model_validate(json.loads(completion.content))
            except (json.JSONDecodeError, ValidationError) as exc:
                if attempt + 1 == self.config.max_attempts:
                    telemetry.status = "failed"
                    telemetry.error = "model output did not match the summary schema"
                    raise InvalidModelOutput(telemetry.error) from exc
                messages.extend(
                    [
                        {"role": "assistant", "content": completion.content},
                        {
                            "role": "user",
                            "content": (
                                "Correct the previous response to match the required "
                                "JSON schema exactly. Return JSON only."
                            ),
                        },
                    ]
                )
                continue

            telemetry.status = "succeeded"
            return summary

        telemetry.status = "failed"
        telemetry.error = "model output could not be validated"
        raise InvalidModelOutput(telemetry.error)