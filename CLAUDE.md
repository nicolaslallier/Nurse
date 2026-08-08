# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project status

This repository is a fresh scaffold — as of now it contains only this file and a `README.md`. No backend, frontend, or build tooling has been created yet. The sections below describe the intended architecture as agreed with the user; update this file as the real structure is built out (add actual build/lint/test commands once they exist — do not assume the placeholders below without verifying against the current code).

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

No build, lint, or test tooling exists yet. Once the backend and front ends are scaffolded, replace this section with the actual commands (e.g. `uvicorn` entrypoint and `pytest` for the backend, `npm run dev`/`build`/`test` for each frontend) — do not guess at commands that haven't been verified to work.
