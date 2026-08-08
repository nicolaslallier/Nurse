from fastapi.testclient import TestClient

from app import lmstudio, store
from app.lmstudio import LMStudioError
from app.main import app

client = TestClient(app)


def test_llm_health_ok(monkeypatch) -> None:
    async def fake_check_connection():
        return {
            "base_url": "http://127.0.0.1:1234/v1",
            "configured_model": "google/gemma-4-26b-a4b-qat",
            "model_loaded": True,
            "available_models": ["google/gemma-4-26b-a4b-qat"],
        }

    monkeypatch.setattr(lmstudio, "check_connection", fake_check_connection)

    response = client.get("/llm/health")

    assert response.status_code == 200
    assert response.json()["model_loaded"] is True


def test_llm_health_unreachable(monkeypatch) -> None:
    async def fake_check_connection():
        raise LMStudioError("Could not reach LM Studio at http://127.0.0.1:1234/v1: boom")

    monkeypatch.setattr(lmstudio, "check_connection", fake_check_connection)

    response = client.get("/llm/health")

    assert response.status_code == 502
    assert "Could not reach LM Studio" in response.json()["detail"]


def test_llm_chat_ok(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "nurse.db")

    async def fake_chat_completion(messages, **kwargs):
        assert messages == [{"role": "user", "content": "hello"}]
        return {"choices": [{"message": {"role": "assistant", "content": "hi there"}}]}

    monkeypatch.setattr(lmstudio, "chat_completion", fake_chat_completion)

    response = client.post(
        "/llm/chat",
        json={"session_id": "session-1", "messages": [{"role": "user", "content": "hello"}]},
    )

    assert response.status_code == 200
    assert response.json()["choices"][0]["message"]["content"] == "hi there"


def test_llm_chat_unreachable(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "nurse.db")

    async def fake_chat_completion(messages, **kwargs):
        raise LMStudioError("LM Studio request failed: boom")

    monkeypatch.setattr(lmstudio, "chat_completion", fake_chat_completion)

    response = client.post(
        "/llm/chat",
        json={"session_id": "session-1", "messages": [{"role": "user", "content": "hello"}]},
    )

    assert response.status_code == 502
