from fastapi.testclient import TestClient

from app import lmstudio
from app.main import app

client = TestClient(app)


def test_current_scenario_returns_chest_pain_brief() -> None:
    response = client.get("/scenario")

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == "chest_pain"
    assert "title" in body
    assert "brief" in body


def test_llm_chat_injects_patient_persona_system_prompt(monkeypatch, nurse_headers) -> None:
    captured = {}

    async def fake_chat_completion(messages, **kwargs):
        captured["messages"] = messages
        return {"choices": [{"message": {"role": "assistant", "content": "reply"}}]}

    monkeypatch.setattr(lmstudio, "chat_completion", fake_chat_completion)

    session_id = client.post("/sessions", json={}, headers=nurse_headers).json()["session_id"]
    client.post(
        "/llm/chat",
        json={"session_id": session_id, "messages": [{"role": "user", "content": "Bonjour"}]},
        headers=nurse_headers,
    )

    system_message = captured["messages"][0]
    assert system_message["role"] == "system"
    assert "Réjean Gagné" in system_message["content"]
    assert "IA" in system_message["content"]
