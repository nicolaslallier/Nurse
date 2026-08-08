# Nurse

Multi-layer application for simulating and grading a nursing exam interaction.

## Subprojects

- [`backend/`](backend/) — Python + FastAPI service, single integration point with LM Studio.
- [`frontend-nurse/`](frontend-nurse/) — React + TypeScript app for the nurse taking the exam.
- [`frontend-examiner/`](frontend-examiner/) — React + TypeScript app for the examiner supervising the session.

## Quick start

See each subproject's own README for run instructions. In short: start the backend first (port 8001), then either frontend (ports 5173/5174).
