An enterprise support-and-knowledge copilot project built throughout the Python to Agentic AI program. The project now includes an async FastAPI service for ingesting and browsing its support corpus.

## Run the API locally

From the project directory, set the folder that contains files the API may ingest, then start the service:

```powershell
$env:ATLAS_DATA_DIR = (Join-Path $PWD "data")
uv run uvicorn atlas_copilot.api:app --reload
```

The service exposes `GET /health`, `POST /ingest`, and `GET /documents`. FastAPI publishes its interactive schema at `/docs` and the OpenAPI document at `/openapi.json`.

Submit paths relative to `ATLAS_DATA_DIR`:

```json
{
	"markdown_paths": ["handbook.md"],
	"csv_paths": ["tickets.csv"],
	"include_rest": false
}
```

Set `ATLAS_TICKETS_API_URL` before starting the service to enable REST ingestion with `"include_rest": true`. If the upstream requires authentication, set `ATLAS_API_TOKEN` as well. REST retries are bounded, and concurrent source loads are limited to five by default.

## Run with Docker

Build the image and mount a read-only data directory at `/data`:

```powershell
docker build -t atlas-copilot .
docker run --rm -p 8000:8000 -v "${PWD}/data:/data:ro" atlas-copilot
```

Check the container health endpoint at `http://localhost:8000/health`. Set `ATLAS_TICKETS_API_URL` and `ATLAS_API_TOKEN` with Docker's `-e` option when REST ingestion needs them.