import uuid
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app import auth, lmstudio, scenarios, store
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


class SessionCreateRequest(BaseModel):
    scenario_id: str | None = None


@app.get("/scenario")
def current_scenario(scenario_id: str | None = None) -> dict[str, str]:
    """The patient case the AI is playing, for the nurse's pre-interview brief."""
    scenario = scenarios.get_scenario(scenario_id)
    return {"id": scenario.id, "title": scenario.title, "brief": scenario.brief}


@app.post("/sessions")
def create_session(
    request: SessionCreateRequest,
    user: auth.CurrentUser = Depends(auth.get_nurse_user),
) -> dict[str, Any]:
    """Mint a new exam session owned by the authenticated nurse."""
    session_id = uuid.uuid4().hex
    return store.create_session(session_id, user.sub, user.username, request.scenario_id)


@app.post("/llm/chat")
async def llm_chat(
    request: ChatRequest,
    user: auth.CurrentUser = Depends(auth.get_nurse_user),
) -> dict[str, Any]:
    session = store.get_session(request.session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="session not found")
    if session["nurse_user_id"] != user.sub:
        raise HTTPException(status_code=403, detail="not your session")
    if session["paused"]:
        raise HTTPException(status_code=409, detail="exam is paused")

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
def list_sessions(user: auth.CurrentUser = Depends(auth.get_examiner_user)) -> list[dict[str, Any]]:
    """All exam sessions with any recorded chat, most recent first — used by the examiner view."""
    return store.list_sessions()


@app.get("/sessions/{session_id}")
def session_status(
    session_id: str,
    user: auth.CurrentUser = Depends(auth.get_current_user),
) -> dict[str, Any]:
    """Lightweight session record (notably `paused`) for the nurse client to
    poll without re-fetching the full transcript on every check."""
    session = store.get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="session not found")

    if "examiner" not in user.roles and not ("nurse" in user.roles and session["nurse_user_id"] == user.sub):
        raise HTTPException(status_code=403, detail="not authorized for this session")

    return session


class PauseRequest(BaseModel):
    paused: bool


@app.patch("/sessions/{session_id}/pause")
def pause_session(
    session_id: str,
    request: PauseRequest,
    user: auth.CurrentUser = Depends(auth.get_examiner_user),
) -> dict[str, Any]:
    """Let the examiner pause the exam to correct the AI without the nurse's
    client sending another message mid-review, and resume it afterwards."""
    session = store.get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="session not found")

    store.claim_examiner(session_id, user.sub, user.username)
    updated = store.set_paused(session_id, request.paused)
    if updated is None:
        raise HTTPException(status_code=404, detail="session not found")
    return updated


@app.get("/sessions/{session_id}/messages")
def session_messages(
    session_id: str,
    user: auth.CurrentUser = Depends(auth.get_current_user),
) -> list[dict[str, Any]]:
    """Full persisted transcript for one session, for the examiner to watch live or review later,
    or for the owning nurse to hydrate their own chat on reload.

    An examiner viewing a session for the first time claims it as theirs
    (store.claim_examiner) — first viewer wins, mirroring the first-write-wins
    original_content pattern used for corrections.
    """
    session = store.get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="session not found")

    if "examiner" in user.roles:
        store.claim_examiner(session_id, user.sub, user.username)
    elif not ("nurse" in user.roles and session["nurse_user_id"] == user.sub):
        raise HTTPException(status_code=403, detail="not authorized for this session")

    return store.get_messages(session_id)


class MessageCorrection(BaseModel):
    content: str


@app.patch("/sessions/{session_id}/messages/{message_id}")
def correct_message(
    session_id: str,
    message_id: int,
    correction: MessageCorrection,
    user: auth.CurrentUser = Depends(auth.get_examiner_user),
) -> dict[str, Any]:
    """Let the examiner overwrite an AI turn that has gone off track.

    The correction replaces the stored content (the original is kept in
    `original_content` for audit), so it becomes part of the conversation
    history the nurse's client sends back on the next `/llm/chat` call —
    steering the AI's subsequent responses, not just the displayed transcript.
    """
    content = correction.content.strip()
    if not content:
        raise HTTPException(status_code=400, detail="content must not be empty")

    session = store.get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="session not found")

    message = store.get_message(session_id, message_id)
    if message is None:
        raise HTTPException(status_code=404, detail="message not found")
    if message["role"] != "assistant":
        raise HTTPException(status_code=400, detail="only assistant messages can be corrected")

    store.claim_examiner(session_id, user.sub, user.username)
    return store.update_message(session_id, message_id, content, user.sub, user.username)
