An enterprise support-and-knowledge copilot project built throughout the Python to Agentic AI program. The project includes an async FastAPI service for corpus ingestion, document browsing, and schema-validated support-ticket summaries from an OpenAI-compatible model provider.

## Run the API locally

From the project directory, set the folder that contains files the API may ingest, then start the service:

```powershell
$env:ATLAS_DATA_DIR = (Join-Path $PWD "data")
uv run uvicorn atlas_copilot.api:app --reload
```

The service exposes `GET /health`, `POST /ingest`, `GET /documents`, and `POST /summarize`. FastAPI publishes its interactive schema at `/docs` and the OpenAPI document at `/openapi.json`.

Submit paths relative to `ATLAS_DATA_DIR`:

```json
{
	"markdown_paths": ["handbook.md"],
	"csv_paths": ["tickets.csv"],
	"include_rest": false
}
```

Set `ATLAS_TICKETS_API_URL` before starting the service to enable REST ingestion with `"include_rest": true`. If the upstream requires authentication, set `ATLAS_API_TOKEN` as well. REST retries are bounded, and concurrent source loads are limited to five by default.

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