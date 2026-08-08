# Nurse Backend

FastAPI service. Single integration point with LM Studio (integration not implemented yet — this is base scaffolding only).

## Run

```bash
poetry install
poetry run uvicorn app.main:app --reload --port 8001
```

Health check: `curl http://localhost:8001/health`

## Test

```bash
poetry run pytest
```
