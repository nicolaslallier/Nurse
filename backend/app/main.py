from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app import lmstudio
from app.lmstudio import LMStudioError

app = FastAPI(title="Nurse Backend")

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
    messages: list[ChatMessage]


@app.post("/llm/chat")
async def llm_chat(request: ChatRequest) -> dict[str, Any]:
    try:
        return await lmstudio.chat_completion(
            [message.model_dump() for message in request.messages]
        )
    except LMStudioError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
