An enterprise support-and-knowledge copilot project built throughout the Python to Agentic AI program. The project includes an async FastAPI service for corpus ingestion, document browsing, and schema-validated support-ticket summaries from an OpenAI-compatible model provider.

## Run the API locally

From the project directory, set the folder that contains files the API may ingest, then start the service:

```powershell
$env:ATLAS_DATA_DIR = (Join-Path $PWD "data")
uv run uvicorn atlas_copilot.api:app --reload
```

The service exposes `GET /health`, `POST /ingest`, `GET /documents`, `POST /ask`, `POST /ask/stream`, and `POST /summarize`. FastAPI publishes its interactive schema at `/docs` and the OpenAPI document at `/openapi.json`.

The LCEL knowledge chain accepts `question`, optional `allowed_sources`, and `session_id` in `/ask` and `/ask/stream`. Memory is bounded to the six most recent turns per session. `/ask/stream` emits `sources`, `status`, `token`, and `done` Server-Sent Events.

The bounded ReAct agent is available at `POST /agent/stream`. It supports `knowledge_search`, `ticket_lookup`, and `calculator` tools with configurable `max_steps` and `max_cost`. `/agent/stream` emits live `trace`, `status`, `token`, and `done` events; trace events contain only the action, input, observation, thought summary, and estimated cost, not hidden chain-of-thought.

Agent v2 uses a LangGraph state machine at `POST /agent/v2/stream`. Its graph state includes the question, selected action, observation, retry count, step count, estimated cost, status, answer, and trace. The app-scoped checkpointer persists runs by `session_id`; `POST /agent/resume` resumes the checkpointed thread. Graph events stream node, trace, status, token, and completion updates into the React client.

The atlas-mcp server exposes only read-only `knowledge_search` and `ticket_lookup` tools. Start it over stdio with:

```powershell
$env:ATLAS_DATA_DIR = (Join-Path $PWD "data")
$env:ATLAS_MCP_TOKEN = "<token>"
uv run python scripts/atlas_mcp_server.py
```

Set `ATLAS_MCP_TOKEN` to require bearer-token authentication. `knowledge_search` requires `knowledge.read`; `ticket_lookup` requires `tickets.read`. External-write tools are intentionally not exposed. MCP tool output is sanitized before specialist state receives it, blocking instruction override, hidden-system prompt, secret/credential, and tool-injection patterns.

The Day 18 regression layer provides `GET /metrics`, `GET /evaluations`, and `POST /guardrails/check`. `/metrics` reports agent latency, token estimates and cost; `/evaluations` runs the 30-case trajectory suite. `/guardrails/check` validates input, redacts PII, blocks prompt injection, and reports its decisions. `/ask` and `/ask/stream` apply the same input/output guardrails.

The GitHub Actions workflow `.github/workflows/day18-regression.yml` runs API tests, the 30-case agent quality gate, React tests, and the production build. A trajectory pass rate below 85% blocks the merge.

Agent v3 uses a supervisor-led team graph. `POST /agent/v3/stream` routes the request to the Researcher, Resolver, or Writer specialist and streams specialist events. Consequential external writes pause at `POST /agent/v3/stream` with an approval payload; `POST /agent/v3/approval` resumes the exact thread with approval or denial. `GET /agent/v3/status/{session_id}` returns the paused state. Approved writes are recorded in the checkpointed state; denied writes perform no external action.

Submit paths relative to `ATLAS_DATA_DIR`:

```json
{
	"markdown_paths": ["handbook.md"],
	"csv_paths": ["tickets.csv"],
	"include_rest": false
}
```

Set `ATLAS_TICKETS_API_URL` before starting the service to enable REST ingestion with `"include_rest": true`. If the upstream requires authentication, set `ATLAS_API_TOKEN` as well. REST retries are bounded, and concurrent source loads are limited to five by default.

To enable LangSmith tracing for the LCEL chain, configure:

```powershell
$env:LANGSMITH_API_KEY = "<key>"
$env:LANGSMITH_TRACING = "true"
$env:LANGSMITH_PROJECT = "atlas-copilot"
```

Tracing is disabled when `LANGSMITH_TRACING` and `LANGCHAIN_TRACING_V2` are unset.

For ticket summaries, configure `OPENAI_API_KEY`. `OPENAI_BASE_URL` and `OPENAI_MODEL` select an OpenAI-compatible provider and model. The default timeout is 15 seconds, the default maximum is two attempts, and the default per-request cost cap is `$0.01`. Configure `LLM_INPUT_COST_PER_MILLION` and `LLM_OUTPUT_COST_PER_MILLION` to match the provider's current pricing. Each summary request's token usage, estimated and actual cost, outcome, and request ID are stored in SQLite at `ATLAS_TELEMETRY_DB`, which defaults to `telemetry.sqlite3` inside `ATLAS_DATA_DIR`.

Example summary request:

```json
{
	"ticket_id": "T-101",
	"subject": "Reset link expired",
	"description": "The customer cannot sign in."
}
```

The response contains `severity`, `category`, `entities`, and `summary`. The request ID is returned in the `X-Request-ID` header.

## Run with Docker

Build the image and mount a data directory at `/data`. The mount must be writable because the API stores SQLite telemetry there:

```powershell
docker build -t atlas-copilot .
docker run --rm -p 8000:8000 -v "${PWD}/data:/data" -e OPENAI_API_KEY atlas-copilot
```

Check the container health endpoint at `http://localhost:8000/health`. Set `ATLAS_TICKETS_API_URL` and `ATLAS_API_TOKEN` with Docker's `-e` option when REST ingestion needs them. The model API key is passed from the host environment and is not stored in the image.

## Run the web client

The React + TypeScript client lives in `web/`. Install its dependencies and start Vite:

```powershell
Set-Location .\web
npm.cmd install
npm.cmd run dev
```

Open `http://localhost:5173`. To make summary requests work, start the API in another terminal at `http://localhost:8000` and configure `OPENAI_API_KEY` there. Vite proxies `/api/*` to the FastAPI service.

Run the UI tests and production build from `web/`:

```powershell
npm.cmd test
npm.cmd run build
npm.cmd audit
```