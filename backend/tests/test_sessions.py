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


def test_examiner_can_correct_an_assistant_message(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "nurse.db")

    async def fake_chat_completion(messages, **kwargs):
        return {"choices": [{"message": {"role": "assistant", "content": "off track reply"}}]}

    monkeypatch.setattr(lmstudio, "chat_completion", fake_chat_completion)

    client.post(
        "/llm/chat",
        json={"session_id": "session-1", "messages": [{"role": "user", "content": "hello"}]},
    )
    messages = client.get("/sessions/session-1/messages").json()
    assistant_message = next(m for m in messages if m["role"] == "assistant")

    response = client.patch(
        f"/sessions/session-1/messages/{assistant_message['id']}",
        json={"content": "back on track reply"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["content"] == "back on track reply"
    assert body["original_content"] == "off track reply"
    assert body["corrected_at"] is not None

    messages = client.get("/sessions/session-1/messages").json()
    assert [m["content"] for m in messages] == ["hello", "back on track reply"]


def test_correcting_a_second_time_keeps_the_first_original(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "nurse.db")

    async def fake_chat_completion(messages, **kwargs):
        return {"choices": [{"message": {"role": "assistant", "content": "v1"}}]}

    monkeypatch.setattr(lmstudio, "chat_completion", fake_chat_completion)

    client.post(
        "/llm/chat",
        json={"session_id": "session-1", "messages": [{"role": "user", "content": "hello"}]},
    )
    assistant_message = next(
        m for m in client.get("/sessions/session-1/messages").json() if m["role"] == "assistant"
    )
    message_id = assistant_message["id"]

    client.patch(f"/sessions/session-1/messages/{message_id}", json={"content": "v2"})
    response = client.patch(f"/sessions/session-1/messages/{message_id}", json={"content": "v3"})

    assert response.status_code == 200
    assert response.json()["content"] == "v3"
    assert response.json()["original_content"] == "v1"


def test_cannot_correct_a_user_message(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "nurse.db")

    async def fake_chat_completion(messages, **kwargs):
        return {"choices": [{"message": {"role": "assistant", "content": "reply"}}]}

    monkeypatch.setattr(lmstudio, "chat_completion", fake_chat_completion)

    client.post(
        "/llm/chat",
        json={"session_id": "session-1", "messages": [{"role": "user", "content": "hello"}]},
    )
    user_message = next(
        m for m in client.get("/sessions/session-1/messages").json() if m["role"] == "user"
    )

    response = client.patch(
        f"/sessions/session-1/messages/{user_message['id']}", json={"content": "cheating"}
    )

    assert response.status_code == 400


def test_correcting_unknown_message_returns_404(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "nurse.db")

    response = client.patch("/sessions/session-1/messages/999", json={"content": "anything"})

    assert response.status_code == 404


def test_correction_content_must_not_be_blank(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "nurse.db")

    async def fake_chat_completion(messages, **kwargs):
        return {"choices": [{"message": {"role": "assistant", "content": "reply"}}]}

    monkeypatch.setattr(lmstudio, "chat_completion", fake_chat_completion)

    client.post(
        "/llm/chat",
        json={"session_id": "session-1", "messages": [{"role": "user", "content": "hello"}]},
    )
    assistant_message = next(
        m for m in client.get("/sessions/session-1/messages").json() if m["role"] == "assistant"
    )

    response = client.patch(
        f"/sessions/session-1/messages/{assistant_message['id']}", json={"content": "   "}
    )

    assert response.status_code == 400
