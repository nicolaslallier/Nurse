from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app import lmstudio, store
from app.lmstudio import LMStudioError


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    store.init_db()
    yield


app = FastAPI(title="Nurse Backend", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://localhost:5174",
    ],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/llm/health")
async def llm_health() -> dict[str, Any]:
    try:
        return await lmstudio.check_connection()
    except LMStudioError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


class ChatMessage(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    session_id: str
    messages: list[ChatMessage]


@app.post("/llm/chat")
async def llm_chat(request: ChatRequest) -> dict[str, Any]:
    if not request.messages:
        raise HTTPException(status_code=400, detail="messages must not be empty")

    latest = request.messages[-1]
    if latest.role == "user":
        store.save_message(request.session_id, latest.role, latest.content)

    try:
        result = await lmstudio.chat_completion(
            [message.model_dump() for message in request.messages]
        )
    except LMStudioError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    reply = result.get("choices", [{}])[0].get("message", {})
    if reply.get("content"):
        store.save_message(request.session_id, reply.get("role", "assistant"), reply["content"])

    return result


@app.get("/sessions")
def list_sessions() -> list[dict[str, Any]]:
    """All exam sessions with any recorded chat, most recent first — used by the examiner view."""
    return store.list_sessions()


@app.get("/sessions/{session_id}/messages")
def session_messages(session_id: str) -> list[dict[str, Any]]:
    """Full persisted transcript for one session, for the examiner to watch live or review later."""
    return store.get_messages(session_id)
