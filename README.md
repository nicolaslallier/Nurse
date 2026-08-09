# Nurse

Multi-layer application for simulating and grading a nursing exam interaction.

## Subprojects

- [`backend/`](backend/) — Python + FastAPI service, single integration point with LM Studio.
- [`frontend-nurse/`](frontend-nurse/) — React + TypeScript app for the nurse taking the exam.
- [`frontend-examiner/`](frontend-examiner/) — React + TypeScript app for the examiner supervising the session.

## Quick start

See each subproject's own README for run instructions. In short: start the backend first (port 8001), then either frontend (ports 5173/5174).

## Demo login credentials

Both frontends authenticate via the shared Keycloak instance (realm `nurse`, see the sibling `Infra` repo's `keycloak/realm-import/nurse-realm.json`). Two demo accounts are seeded there:

| Role     | Username        | Password                  |
|----------|-----------------|----------------------------|
| Nurse    | `nurse.demo`    | `pCUhdqzrSt3FqyidzdEUGsda` |
| Examiner | `examiner.demo` | `47ssDahwMTOP6K5Y2TINWROi` |

These passwords are set by `NURSE_SEED_PASSWORD`/`EXAMINER_SEED_PASSWORD` in Infra's `.env` and applied via `scripts/keycloak-seed-users.sh` (`make keycloak-seed-users` in the Infra repo). If those values change there, update this table to match.

## Docker

The whole stack (backend + both frontends) can run in Docker via Compose, with source mounted for hot reload:

```bash
docker compose up --build
# or: make docker-up
```

- backend → http://localhost:8001
- frontend-nurse → http://localhost:5173
- frontend-examiner → http://localhost:5174

`make docker-build`, `make docker-down`, and `make docker-logs` are also available.
