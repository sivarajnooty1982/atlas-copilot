# Atlas Copilot: Day 5 Step-by-Step Guide

**First Contact with LLMs - Reliable Model Calls**

Day 5 adds a reliable ticket summarizer to the Day 4 API. The model provider is replaceable, its response is validated before it reaches a caller, each call is bounded by a timeout and cost budget, and token/cost telemetry is persisted in SQLite.

Run commands from the project directory:

```powershell
Set-Location D:\Project\AgenticProject\atlas-copilot
```

## 1. Start from the Day 4 service

Check that the API and ingestion package are present. Keep generated `.coverage` data out of commits.

```powershell
git status --short
Get-ChildItem src\atlas_copilot
```

Day 5 uses the existing `httpx` and Pydantic dependencies, so no new package is required.

## 2. Define the summary contracts

Create `src/atlas_copilot/summarization.py`. The input is a support ticket. The output has exactly four fields; unknown fields, invalid severities, blank strings, and malformed entities are rejected.

```python
from pydantic import BaseModel, ConfigDict, Field, field_validator
from typing import Literal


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
```

## 3. Abstract the model provider

Keep the summarization workflow independent of a vendor. Define a protocol that providers implement, plus a small completion object carrying the provider's reported usage.

```python
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol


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
```

Implement `OpenAICompatibleProvider` in the same module using `httpx.AsyncClient`. Send a JSON-only chat-completions request with a timeout. Read `choices[0].message.content`, `usage.prompt_tokens`, and `usage.completion_tokens`; convert HTTP, timeout, and malformed provider responses to `ModelProviderError`. The provider reads `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `OPENAI_MODEL`, and `LLM_TIMEOUT_SECONDS` from the environment. The full adapter is in `src/atlas_copilot/summarization.py`.

## 4. Bound retries and cost

Configure one or two attempts by default, no more than three, a maximum of 512 output tokens, and a default cost cap of `$0.01` per request. Provider pricing is configurable; set both rates to match the current model pricing.

```python
@dataclass(frozen=True, slots=True)
class SummarizerConfig:
    max_attempts: int = 2
    max_output_tokens: int = 512
    max_cost_usd: float = 0.01
    input_cost_per_million: float = 0.15
    output_cost_per_million: float = 0.60
```

Before sending a request, estimate the worst-case cost from the UTF-8 prompt size, retry allowance, maximum output tokens, and configured rates. Reject over-budget work before calling the provider. After each response, calculate cost from actual provider-reported token counts and stop if the cap is exceeded. The preflight is intentionally conservative; provider rates must be kept current.

Parse the response with `json.loads`, then validate it with `TicketSummary.model_validate`. If JSON parsing or schema validation fails, issue one correction attempt. If it still fails, return an error rather than unvalidated text. Provider timeouts and other provider errors are not retried as malformed output.

## 5. Persist telemetry in SQLite

Create `src/atlas_copilot/telemetry.py`. Store one row for each valid summary request, including failures and cost rejections.

```sql
CREATE TABLE IF NOT EXISTS llm_telemetry (
    request_id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    model TEXT NOT NULL,
    input_tokens INTEGER NOT NULL,
    output_tokens INTEGER NOT NULL,
    estimated_cost_usd REAL NOT NULL,
    cost_usd REAL NOT NULL,
    attempts INTEGER NOT NULL,
    status TEXT NOT NULL,
    error TEXT
);
```

Run SQLite reads and writes with `asyncio.to_thread` so disk work does not block the event loop. Close each SQLite connection after its transaction. By default, telemetry is stored at `ATLAS_DATA_DIR/telemetry.sqlite3`; override the path with `ATLAS_TELEMETRY_DB`.

## 6. Add `POST /summarize`

In `src/atlas_copilot/api.py`, inject a `Summarizer` and `TelemetryStore` into `create_app`. The endpoint creates a unique request ID, calls the summarizer, and writes telemetry in a `finally` block so both successful and failed model calls are recorded.

```python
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
        raise HTTPException(status_code=status_code, detail=str(failure)) from failure
    if summary is None:
        raise HTTPException(status_code=502, detail="summary was not produced")
    return summary
```

The success body is the validated `{severity, category, entities, summary}` object. The request ID is in the `X-Request-ID` response header. A cost-cap rejection returns HTTP 429; provider and invalid-output failures return HTTP 502. FastAPI includes the endpoint in `/docs` and `/openapi.json`.

## 7. Test success and failure paths

Use a fake implementation of `LLMProvider` in tests so no API key or network is needed. Cover valid output, malformed JSON followed by valid output, invalid output after the retry limit, cost rejection before provider invocation, timeout/provider failure, and persistence of success and failure telemetry.

```powershell
uv run pytest tests/test_api.py tests/test_summarization.py --no-cov -q
uv run ruff check .
uv run mypy
uv run pytest -q
```

The repository's full test command enforces an 80% total coverage threshold; a test-only run can fall below that threshold unless the rest of the suite is included.

## 8. Configure and run locally

Set your provider API key in the shell rather than in source code. Adjust the model and pricing environment variables for the provider account you use.

```powershell
$env:OPENAI_API_KEY = "your-key"
$env:OPENAI_MODEL = "gpt-4o-mini"
$env:LLM_TIMEOUT_SECONDS = "15"
$env:LLM_MAX_ATTEMPTS = "2"
$env:LLM_MAX_OUTPUT_TOKENS = "512"
$env:LLM_MAX_COST_USD = "0.01"
$env:LLM_INPUT_COST_PER_MILLION = "0.15"
$env:LLM_OUTPUT_COST_PER_MILLION = "0.60"
$env:ATLAS_DATA_DIR = Join-Path $PWD "data"
uv run uvicorn atlas_copilot.api:app --reload
```

In a second terminal, submit a ticket:

```powershell
$body = @{
    ticket_id = "T-101"
    subject = "Reset link expired"
    description = "The customer cannot sign in."
} | ConvertTo-Json

Invoke-RestMethod -Method Post `
    -Uri http://127.0.0.1:8000/summarize `
    -ContentType "application/json" `
    -Body $body
```

The JSON response contains the severity, category, entities, and summary. The SQLite database is created under the data directory unless `ATLAS_TELEMETRY_DB` is set.

## 9. Run the Day 5 container

Build the existing Day 4 Docker image and mount `/data` read/write so SQLite can persist telemetry. Pass the provider key at runtime; never bake it into the image.

```powershell
docker build -t atlas-copilot .
docker run --rm -p 8000:8000 `
    -v "${PWD}/data:/data" `
    -e OPENAI_API_KEY `
    atlas-copilot
```

Verify `http://localhost:8000/health`, then call `POST http://localhost:8000/summarize`. The persisted request telemetry is in `data\telemetry.sqlite3` on the host.

## Final outcome

Atlas Copilot now has a provider-abstracted summarization service, a schema-validated `POST /summarize` endpoint, bounded timeout/retry/output/cost behavior, and durable token and cost telemetry for every valid summary request.