from typing import Any

import httpx

from app.config import LM_STUDIO_BASE_URL, LM_STUDIO_MODEL

REQUEST_TIMEOUT = 30.0


class LMStudioError(Exception):
    """Raised when LM Studio can't be reached or returns an error."""


async def check_connection() -> dict[str, Any]:
    """Ping LM Studio and report whether the configured model is loaded."""
    try:
        async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as client:
            response = await client.get(f"{LM_STUDIO_BASE_URL}/models")
            response.raise_for_status()
    except httpx.HTTPError as exc:
        raise LMStudioError(f"Could not reach LM Studio at {LM_STUDIO_BASE_URL}: {exc}") from exc

    model_ids = [model["id"] for model in response.json().get("data", [])]
    return {
        "base_url": LM_STUDIO_BASE_URL,
        "configured_model": LM_STUDIO_MODEL,
        "model_loaded": LM_STUDIO_MODEL in model_ids,
        "available_models": model_ids,
    }


async def chat_completion(messages: list[dict[str, str]], **kwargs: Any) -> dict[str, Any]:
    """Forward a chat completion request to LM Studio's OpenAI-compatible API."""
    payload = {"model": LM_STUDIO_MODEL, "messages": messages, **kwargs}

    try:
        async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as client:
            response = await client.post(f"{LM_STUDIO_BASE_URL}/chat/completions", json=payload)
            response.raise_for_status()
    except httpx.HTTPError as exc:
        raise LMStudioError(f"LM Studio request failed: {exc}") from exc

    return response.json()
