from fastapi.testclient import TestClient

from app import lmstudio, store
from app.main import app

client = TestClient(app)


def test_llm_chat_persists_and_exposes_transcript(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "nurse.db")

    async def fake_chat_completion(messages, **kwargs):
        return {"choices": [{"message": {"role": "assistant", "content": "hi there"}}]}

    monkeypatch.setattr(lmstudio, "chat_completion", fake_chat_completion)

    response = client.post(
        "/llm/chat",
        json={"session_id": "session-1", "messages": [{"role": "user", "content": "hello"}]},
    )
    assert response.status_code == 200

    sessions = client.get("/sessions").json()
    assert len(sessions) == 1
    assert sessions[0]["session_id"] == "session-1"
    assert sessions[0]["message_count"] == 2

    messages = client.get("/sessions/session-1/messages").json()
    assert [m["role"] for m in messages] == ["user", "assistant"]
    assert [m["content"] for m in messages] == ["hello", "hi there"]


def test_sessions_are_isolated_by_session_id(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "nurse.db")

    async def fake_chat_completion(messages, **kwargs):
        return {"choices": [{"message": {"role": "assistant", "content": "reply"}}]}

    monkeypatch.setattr(lmstudio, "chat_completion", fake_chat_completion)

    client.post("/llm/chat", json={"session_id": "a", "messages": [{"role": "user", "content": "from a"}]})
    client.post("/llm/chat", json={"session_id": "b", "messages": [{"role": "user", "content": "from b"}]})

    session_ids = {s["session_id"] for s in client.get("/sessions").json()}
    assert session_ids == {"a", "b"}

    messages_a = client.get("/sessions/a/messages").json()
    assert [m["content"] for m in messages_a] == ["from a", "reply"]


def test_unknown_session_returns_empty_transcript(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "nurse.db")

    response = client.get("/sessions/does-not-exist/messages")

    assert response.status_code == 200
    assert response.json() == []


def test_llm_chat_requires_messages(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "nurse.db")

    response = client.post("/llm/chat", json={"session_id": "session-1", "messages": []})

    assert response.status_code == 400
