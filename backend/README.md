# Nurse Backend

FastAPI service. Single integration point with LM Studio.

## Run

```bash
poetry install
poetry run uvicorn app.main:app --reload --port 8001
```

Health check: `curl http://localhost:8001/health`

## LM Studio integration

The backend talks to LM Studio's OpenAI-compatible API. Start LM Studio, load a model, and enable its local server (default `http://127.0.0.1:1234`).

Configure via environment variables (defaults shown):

```bash
LM_STUDIO_BASE_URL=http://127.0.0.1:1234/v1
LM_STUDIO_MODEL=google/gemma-4-26b-a4b-qat
```

Endpoints:

- `GET /llm/health` — pings LM Studio and reports whether the configured model is loaded, e.g. `curl http://localhost:8001/llm/health`
- `POST /llm/chat` — forwards `{"messages": [{"role": "user", "content": "..."}]}` to LM Studio's chat completions endpoint and returns its response

When running via Docker Compose, the backend container reaches LM Studio on the host through `host.docker.internal` (already configured in the root `docker-compose.yml`).

## Test

```bash
poetry run pytest
```
