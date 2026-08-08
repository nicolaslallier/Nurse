from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app import lmstudio, scenarios, store
from app.lmstudio import LMStudioError


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    store.init_db()
    yield
    store.close_db()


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
    scenario_id: str | None = None


@app.get("/scenario")
def current_scenario(scenario_id: str | None = None) -> dict[str, str]:
    """The patient case the AI is playing, for the nurse's pre-interview brief."""
    scenario = scenarios.get_scenario(scenario_id)
    return {"id": scenario.id, "title": scenario.title, "brief": scenario.brief}


@app.post("/llm/chat")
async def llm_chat(request: ChatRequest) -> dict[str, Any]:
    if not request.messages:
        raise HTTPException(status_code=400, detail="messages must not be empty")

    latest = request.messages[-1]
    if latest.role == "user":
        store.save_message(request.session_id, latest.role, latest.content)

    scenario = scenarios.get_scenario(request.scenario_id)
    system_message = {"role": "system", "content": scenario.system_prompt}

    try:
        result = await lmstudio.chat_completion(
            [system_message] + [message.model_dump() for message in request.messages]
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


class MessageCorrection(BaseModel):
    content: str


@app.patch("/sessions/{session_id}/messages/{message_id}")
def correct_message(session_id: str, message_id: int, correction: MessageCorrection) -> dict[str, Any]:
    """Let the examiner overwrite an AI turn that has gone off track.

    The correction replaces the stored content (the original is kept in
    `original_content` for audit), so it becomes part of the conversation
    history the nurse's client sends back on the next `/llm/chat` call —
    steering the AI's subsequent responses, not just the displayed transcript.
    """
    content = correction.content.strip()
    if not content:
        raise HTTPException(status_code=400, detail="content must not be empty")

    message = store.get_message(session_id, message_id)
    if message is None:
        raise HTTPException(status_code=404, detail="message not found")
    if message["role"] != "assistant":
        raise HTTPException(status_code=400, detail="only assistant messages can be corrected")

    return store.update_message(session_id, message_id, content)
