# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project status

Basic scaffolding exists for all three subprojects (`backend`, `frontend-nurse`, `frontend-examiner`) — each runs and the frontends successfully call the backend's `/health` endpoint. The backend now connects to LM Studio (`app/lmstudio.py`, config in `app/config.py`) via `GET /llm/health` and `POST /llm/chat`, both exercised against a live LM Studio instance.

Every nurse/AI turn is now persisted server-side: `frontend-nurse` generates a per-tab `session_id` (`crypto.randomUUID()`, kept in `sessionStorage`) and sends it with each `/llm/chat` call; the backend writes each user + assistant message to PostgreSQL (`app/store.py`, a `psycopg_pool.ConnectionPool` opened in the FastAPI lifespan) keyed by that `session_id`. `GET /sessions` lists all sessions (id, message count, last activity) and `GET /sessions/{session_id}/messages` returns the full transcript — `frontend-examiner` polls both to show a live-updating view of every exam conversation, and the Postgres data doubles as the durable record for later review. `frontend-nurse` also hydrates its chat from that same transcript endpoint on load, so a page reload doesn't lose history and stays in sync with the backend's session.

### PostgreSQL persistence (shared Infra cluster, not SQLite)

The backend no longer uses a local SQLite file — it connects to the `nurse` database/role on the shared Postgres cluster in the sibling `Infra` repo (`/Users/nicolaslallier/Claude/Infra`, `postgres:18-alpine` via Docker Compose), provisioned there the same way as every other app in that stack (`postgres/initdb/10-provision-apps.sh`, `APP_DATABASES` in Infra's `.env`). This backend repo doesn't own the database — it's just one more tenant on Infra's cluster, isolated from other apps' databases by Postgres role/`CONNECT` privileges.

- **Connection settings** (`app/config.py`): `NURSE_DB_HOST`/`PORT`/`NAME`/`USER`/`PASSWORD` env vars build a `postgresql://` DSN. Defaults (`localhost:5432`, db/user `nurse`) target Infra's NGINX `stream{}` passthrough (`127.0.0.1:5432`, see Infra's CLAUDE.md "Single-ingress rule") for local `poetry run uvicorn` dev. `config.py` also loads `backend/.env` via `python-dotenv` so `NURSE_DB_PASSWORD` doesn't need to be exported by hand — copy `backend/.env.example` to `backend/.env` and fill in the password (must match `NURSE_DB_PASSWORD` in Infra's own `.env`, since that's the password the `nurse` role was actually provisioned with).
- **Docker Compose** (`docker-compose.yml`, root of this repo): the `backend` service joins the external `infra-net` network *in addition to* this repo's own `default` network — `default` is how `frontend-nurse`/`frontend-examiner` still reach `backend`, `infra-net` is how `backend` reaches the `postgres` service by its Compose service name (`NURSE_DB_HOST=postgres` is hardcoded there, since that hostname only resolves inside `infra-net`). `infra-net` must already exist (`make net` or `make init` in the Infra repo) before `docker compose up` here. The root `.env` (copy from `.env.example`) supplies `NURSE_DB_PASSWORD` the same way `backend/.env` does for local dev.
- **Adding this DB to a fresh Infra cluster**: add `nurse` to `APP_DATABASES` and a matching `NURSE_DB_PASSWORD` in Infra's `.env`, then either let a first `make up` provision it via `docker-entrypoint-initdb.d`, or run `scripts/provision-app.sh nurse` from the Infra repo against an already-running cluster (idempotent, doesn't touch other apps' data).
- **Schema**: one `messages` table (`BIGSERIAL id`, `session_id`, `role`, `content`, `original_content`, `corrected_at TIMESTAMPTZ`, `created_at TIMESTAMPTZ DEFAULT now()`), created by `store.init_db()` in the lifespan startup (`CREATE TABLE IF NOT EXISTS` — no migration framework yet, fine for the one table that exists so far). Timestamps are serialized to ISO 8601 strings in API responses (`store._serialize`) to keep the JSON shape the frontends already expect.
- **Tests** (`backend/tests/`) need a real reachable Postgres — there's no SQLite fallback or mocked store anymore. `tests/conftest.py` creates the schema once per test session and truncates `messages` before every test for isolation, running against the same `nurse` database local dev uses (no separate test database/schema yet).

The examiner can now correct an AI turn that's gone off track: `PATCH /sessions/{session_id}/messages/{message_id}` (assistant messages only) overwrites the stored content, keeping the pre-correction text in `original_content` for audit and stamping `corrected_at`. `frontend-examiner` exposes this as an inline "Correct" editor on AI bubbles. There's no in-flight/streaming interception — corrections apply to an already-completed turn — but since `frontend-nurse` polls the transcript and rebuilds its `/llm/chat` history from those (possibly-corrected) messages, a correction does feed into the AI's context on its next turn, not just the displayed transcript. This is still simple (polling, not websockets, no auth/multi-examiner concerns, positional reconciliation between the nurse's local state and the canonical transcript rather than message IDs threaded through the chat response).

The examiner can also pause a session while correcting the AI: `sessions.paused` (`BOOLEAN`, default `false`) is toggled via `PATCH /sessions/{session_id}/pause` (`{paused: bool}`, examiner-only, also claims the session like the correction endpoint). `POST /llm/chat` rejects with `409` while `paused` is true, as a server-side backstop against a race between the nurse's client and the pause toggle. `frontend-nurse` polls a lightweight `GET /sessions/{session_id}` (any authenticated party — the owning nurse or an examiner) every 2s to pick up the flag, shows a blocking "Exam paused" banner, and disables the chat input while paused; `frontend-examiner` shows the same flag (via the existing `/sessions` list poll) as a "Paused" badge and a Pause/Resume button in the transcript header. Same polling-based tradeoffs as corrections — no push notification, so there's up to one poll interval of lag on both sides.

Update this file as the real structure is built out.

## What Nurse is

Nurse is a multi-layer application for simulating and grading a nursing exam interaction:

- **Passing nurse** — the nurse taking the exam. Interacts with an AI that plays the role of the other party in the exam scenario.
- **Examiner** — a human who observes the AI/passing-nurse interaction in real time and can correct the AI if its responses go off track ("go wild"). This is a human-in-the-loop override on top of the AI, not a fully autonomous grader.
- **Backend** — Python, connects to a local **LM Studio** instance to drive the AI side of the passing nurse's exam conversation. It must expose whatever mechanism the examiner front end uses to intervene/correct the AI mid-conversation (e.g. steering or overriding the next AI response) — check the backend's actual API surface once implemented rather than assuming a specific correction mechanism.

## Intended architecture (monorepo)

Planned layout — verify against the actual repo contents before relying on this, since it may have evolved:

```
/backend            # Python backend (FastAPI), integrates with LM Studio
/frontend-nurse      # React + TypeScript app for the passing nurse
/frontend-examiner   # React + TypeScript app for the examiner
```

Key architectural points to keep in mind once code exists:

- The backend is the single integration point with LM Studio — front ends should not talk to LM Studio directly.
- There are two distinct front ends with different roles and likely different permissions/views into the same underlying exam session — look for how session state is shared between the nurse and examiner views (e.g. websockets/polling) when working across both.
- The examiner's correction capability implies the backend needs some notion of an editable/interruptible AI turn, not just a simple request/response proxy to LM Studio. When implementing or modifying the AI interaction loop, check how in-flight AI responses can be intercepted or overridden.

## Stack decisions

- Backend: **Python + FastAPI**
- Front ends: **React + TypeScript** (both `frontend-nurse` and `frontend-examiner`)
- AI integration: **LM Studio** (local LLM serving), called from the backend

## Commands

**Ports**: backend on `8001` (not the uvicorn-conventional 8000 — that port is occupied by an unrelated local Docker service on this machine), frontend-nurse on `5173`, frontend-examiner on `5174`. Both frontends set `strictPort: true` in `vite.config.ts` so a conflict fails loudly instead of silently rebinding outside the backend's CORS allow-list.

Backend uses **Poetry**; if `poetry install`/`poetry env info` fails with a `.pyenv/shims/python` error, it's because the machine's pyenv global is set to "system" with no bare `python` shim — `backend/.python-version` (pyenv local) already pins a working interpreter for this directory, so this shouldn't recur, but if it does, don't change the global pyenv version — fix it scoped to the directory that needs it.

```bash
# backend (from /backend)
poetry install
poetry run uvicorn app.main:app --reload --port 8001
poetry run pytest

# frontend-nurse (from /frontend-nurse)
npm install
npm run dev        # http://localhost:5173

# frontend-examiner (from /frontend-examiner)
npm install
npm run dev        # http://localhost:5174
```

### Docker

The whole stack also runs via Docker Compose (each service has a `Dockerfile`; source is bind-mounted for hot reload — dev servers, not production images):

```bash
docker compose up --build   # or: make docker-up
```

Requires the external `infra-net` Docker network to already exist (`make net` in the sibling `Infra` repo) and its `postgres` service to be up and reachable, since `backend` now joins `infra-net` to reach Postgres — see "PostgreSQL persistence" above.

Backend's Poetry version in `backend/Dockerfile` must stay in sync with whatever generated `backend/poetry.lock` (currently 2.2.1) — a mismatch makes `poetry install` refuse to read the lock file.

No linter/formatter configured for the backend yet (dev deps are just `pytest` + `httpx`). Each frontend has `npm run build` and `npm run lint` (oxlint) from the Vite template, not yet exercised beyond scaffolding.
