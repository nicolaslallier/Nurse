from fastapi.testclient import TestClient

from app import lmstudio
from app.main import app

client = TestClient(app)


def _create_session(headers) -> str:
    return client.post("/sessions", json={}, headers=headers).json()["session_id"]


def test_llm_chat_persists_and_exposes_transcript(monkeypatch, nurse_headers, examiner_headers) -> None:
    async def fake_chat_completion(messages, **kwargs):
        return {"choices": [{"message": {"role": "assistant", "content": "hi there"}}]}

    monkeypatch.setattr(lmstudio, "chat_completion", fake_chat_completion)

    session_id = _create_session(nurse_headers)
    response = client.post(
        "/llm/chat",
        json={"session_id": session_id, "messages": [{"role": "user", "content": "hello"}]},
        headers=nurse_headers,
    )
    assert response.status_code == 200

    sessions = client.get("/sessions", headers=examiner_headers).json()
    assert len(sessions) == 1
    assert sessions[0]["session_id"] == session_id
    assert sessions[0]["message_count"] == 2
    assert sessions[0]["nurse_username"] == "nurse.demo"
    assert sessions[0]["examiner_username"] is None

    messages = client.get(f"/sessions/{session_id}/messages", headers=nurse_headers).json()
    assert [m["role"] for m in messages] == ["user", "assistant"]
    assert [m["content"] for m in messages] == ["hello", "hi there"]


def test_sessions_are_isolated_by_session_id(monkeypatch, nurse_headers, examiner_headers) -> None:
    async def fake_chat_completion(messages, **kwargs):
        return {"choices": [{"message": {"role": "assistant", "content": "reply"}}]}

    monkeypatch.setattr(lmstudio, "chat_completion", fake_chat_completion)

    session_a = _create_session(nurse_headers)
    session_b = _create_session(nurse_headers)
    client.post(
        "/llm/chat",
        json={"session_id": session_a, "messages": [{"role": "user", "content": "from a"}]},
        headers=nurse_headers,
    )
    client.post(
        "/llm/chat",
        json={"session_id": session_b, "messages": [{"role": "user", "content": "from b"}]},
        headers=nurse_headers,
    )

    session_ids = {s["session_id"] for s in client.get("/sessions", headers=examiner_headers).json()}
    assert session_ids == {session_a, session_b}

    messages_a = client.get(f"/sessions/{session_a}/messages", headers=nurse_headers).json()
    assert [m["content"] for m in messages_a] == ["from a", "reply"]


def test_unknown_session_returns_404(examiner_headers) -> None:
    response = client.get("/sessions/does-not-exist/messages", headers=examiner_headers)

    assert response.status_code == 404


def test_llm_chat_requires_messages(nurse_headers) -> None:
    session_id = _create_session(nurse_headers)
    response = client.post(
        "/llm/chat", json={"session_id": session_id, "messages": []}, headers=nurse_headers
    )

    assert response.status_code == 400


def test_llm_chat_requires_auth() -> None:
    response = client.post(
        "/llm/chat", json={"session_id": "whatever", "messages": [{"role": "user", "content": "hi"}]}
    )

    assert response.status_code == 401


def test_nurse_cannot_chat_on_another_nurses_session(nurse_headers, token_factory) -> None:
    session_id = _create_session(nurse_headers)
    other_nurse_headers = {"Authorization": f"Bearer {token_factory('nurse-2', 'other.nurse', ['nurse'])}"}

    response = client.post(
        "/llm/chat",
        json={"session_id": session_id, "messages": [{"role": "user", "content": "hi"}]},
        headers=other_nurse_headers,
    )

    assert response.status_code == 403


def test_llm_chat_on_unknown_session_returns_404(nurse_headers) -> None:
    response = client.post(
        "/llm/chat",
        json={"session_id": "does-not-exist", "messages": [{"role": "user", "content": "hi"}]},
        headers=nurse_headers,
    )

    assert response.status_code == 404


def test_examiner_role_required_for_session_list(nurse_headers) -> None:
    response = client.get("/sessions", headers=nurse_headers)

    assert response.status_code == 403


def test_examiner_role_required_for_correction(nurse_headers) -> None:
    session_id = _create_session(nurse_headers)

    response = client.patch(
        f"/sessions/{session_id}/messages/1", json={"content": "anything"}, headers=nurse_headers
    )

    assert response.status_code == 403


def test_first_examiner_to_view_claims_the_session(
    monkeypatch, nurse_headers, examiner_headers, token_factory
) -> None:
    async def fake_chat_completion(messages, **kwargs):
        return {"choices": [{"message": {"role": "assistant", "content": "reply"}}]}

    monkeypatch.setattr(lmstudio, "chat_completion", fake_chat_completion)

    session_id = _create_session(nurse_headers)
    client.post(
        "/llm/chat",
        json={"session_id": session_id, "messages": [{"role": "user", "content": "hi"}]},
        headers=nurse_headers,
    )

    other_examiner_headers = {
        "Authorization": f"Bearer {token_factory('examiner-2', 'other.examiner', ['examiner'])}"
    }
    client.get(f"/sessions/{session_id}/messages", headers=examiner_headers)
    client.get(f"/sessions/{session_id}/messages", headers=other_examiner_headers)

    sessions = {s["session_id"]: s for s in client.get("/sessions", headers=examiner_headers).json()}
    assert sessions[session_id]["examiner_username"] == "examiner.demo"


def test_examiner_can_correct_an_assistant_message(monkeypatch, nurse_headers, examiner_headers) -> None:
    async def fake_chat_completion(messages, **kwargs):
        return {"choices": [{"message": {"role": "assistant", "content": "off track reply"}}]}

    monkeypatch.setattr(lmstudio, "chat_completion", fake_chat_completion)

    session_id = _create_session(nurse_headers)
    client.post(
        "/llm/chat",
        json={"session_id": session_id, "messages": [{"role": "user", "content": "hello"}]},
        headers=nurse_headers,
    )
    messages = client.get(f"/sessions/{session_id}/messages", headers=nurse_headers).json()
    assistant_message = next(m for m in messages if m["role"] == "assistant")

    response = client.patch(
        f"/sessions/{session_id}/messages/{assistant_message['id']}",
        json={"content": "back on track reply"},
        headers=examiner_headers,
    )

    assert response.status_code == 200
    body = response.json()
    assert body["content"] == "back on track reply"
    assert body["original_content"] == "off track reply"
    assert body["corrected_at"] is not None
    assert body["corrected_by_username"] == "examiner.demo"

    messages = client.get(f"/sessions/{session_id}/messages", headers=nurse_headers).json()
    assert [m["content"] for m in messages] == ["hello", "back on track reply"]


def test_correcting_a_second_time_keeps_the_first_original(monkeypatch, nurse_headers, examiner_headers) -> None:
    async def fake_chat_completion(messages, **kwargs):
        return {"choices": [{"message": {"role": "assistant", "content": "v1"}}]}

    monkeypatch.setattr(lmstudio, "chat_completion", fake_chat_completion)

    session_id = _create_session(nurse_headers)
    client.post(
        "/llm/chat",
        json={"session_id": session_id, "messages": [{"role": "user", "content": "hello"}]},
        headers=nurse_headers,
    )
    assistant_message = next(
        m
        for m in client.get(f"/sessions/{session_id}/messages", headers=nurse_headers).json()
        if m["role"] == "assistant"
    )
    message_id = assistant_message["id"]

    client.patch(f"/sessions/{session_id}/messages/{message_id}", json={"content": "v2"}, headers=examiner_headers)
    response = client.patch(
        f"/sessions/{session_id}/messages/{message_id}", json={"content": "v3"}, headers=examiner_headers
    )

    assert response.status_code == 200
    assert response.json()["content"] == "v3"
    assert response.json()["original_content"] == "v1"


def test_cannot_correct_a_user_message(monkeypatch, nurse_headers, examiner_headers) -> None:
    async def fake_chat_completion(messages, **kwargs):
        return {"choices": [{"message": {"role": "assistant", "content": "reply"}}]}

    monkeypatch.setattr(lmstudio, "chat_completion", fake_chat_completion)

    session_id = _create_session(nurse_headers)
    client.post(
        "/llm/chat",
        json={"session_id": session_id, "messages": [{"role": "user", "content": "hello"}]},
        headers=nurse_headers,
    )
    user_message = next(
        m
        for m in client.get(f"/sessions/{session_id}/messages", headers=nurse_headers).json()
        if m["role"] == "user"
    )

    response = client.patch(
        f"/sessions/{session_id}/messages/{user_message['id']}",
        json={"content": "cheating"},
        headers=examiner_headers,
    )

    assert response.status_code == 400


def test_correcting_unknown_message_returns_404(nurse_headers, examiner_headers) -> None:
    session_id = _create_session(nurse_headers)
    response = client.patch(
        f"/sessions/{session_id}/messages/999", json={"content": "anything"}, headers=examiner_headers
    )

    assert response.status_code == 404


def test_examiner_can_pause_and_resume_session(nurse_headers, examiner_headers) -> None:
    session_id = _create_session(nurse_headers)

    response = client.patch(f"/sessions/{session_id}/pause", json={"paused": True}, headers=examiner_headers)
    assert response.status_code == 200
    assert response.json()["paused"] is True

    status = client.get(f"/sessions/{session_id}", headers=nurse_headers).json()
    assert status["paused"] is True

    sessions = {s["session_id"]: s for s in client.get("/sessions", headers=examiner_headers).json()}
    assert sessions[session_id]["paused"] is True
    assert sessions[session_id]["examiner_username"] == "examiner.demo"

    response = client.patch(f"/sessions/{session_id}/pause", json={"paused": False}, headers=examiner_headers)
    assert response.status_code == 200
    assert response.json()["paused"] is False


def test_nurse_cannot_pause_session(nurse_headers) -> None:
    session_id = _create_session(nurse_headers)

    response = client.patch(f"/sessions/{session_id}/pause", json={"paused": True}, headers=nurse_headers)

    assert response.status_code == 403


def test_pause_unknown_session_returns_404(examiner_headers) -> None:
    response = client.patch("/sessions/does-not-exist/pause", json={"paused": True}, headers=examiner_headers)

    assert response.status_code == 404


def test_llm_chat_blocked_while_paused(nurse_headers, examiner_headers) -> None:
    session_id = _create_session(nurse_headers)
    client.patch(f"/sessions/{session_id}/pause", json={"paused": True}, headers=examiner_headers)

    response = client.post(
        "/llm/chat",
        json={"session_id": session_id, "messages": [{"role": "user", "content": "hi"}]},
        headers=nurse_headers,
    )

    assert response.status_code == 409


def test_llm_chat_resumes_after_unpause(monkeypatch, nurse_headers, examiner_headers) -> None:
    async def fake_chat_completion(messages, **kwargs):
        return {"choices": [{"message": {"role": "assistant", "content": "reply"}}]}

    monkeypatch.setattr(lmstudio, "chat_completion", fake_chat_completion)

    session_id = _create_session(nurse_headers)
    client.patch(f"/sessions/{session_id}/pause", json={"paused": True}, headers=examiner_headers)
    client.patch(f"/sessions/{session_id}/pause", json={"paused": False}, headers=examiner_headers)

    response = client.post(
        "/llm/chat",
        json={"session_id": session_id, "messages": [{"role": "user", "content": "hi"}]},
        headers=nurse_headers,
    )

    assert response.status_code == 200


def test_nurse_cannot_view_status_of_another_nurses_session(nurse_headers, token_factory) -> None:
    session_id = _create_session(nurse_headers)
    other_nurse_headers = {"Authorization": f"Bearer {token_factory('nurse-2', 'other.nurse', ['nurse'])}"}

    response = client.get(f"/sessions/{session_id}", headers=other_nurse_headers)

    assert response.status_code == 403


def test_correction_content_must_not_be_blank(monkeypatch, nurse_headers, examiner_headers) -> None:
    async def fake_chat_completion(messages, **kwargs):
        return {"choices": [{"message": {"role": "assistant", "content": "reply"}}]}

    monkeypatch.setattr(lmstudio, "chat_completion", fake_chat_completion)

    session_id = _create_session(nurse_headers)
    client.post(
        "/llm/chat",
        json={"session_id": session_id, "messages": [{"role": "user", "content": "hello"}]},
        headers=nurse_headers,
    )
    assistant_message = next(
        m
        for m in client.get(f"/sessions/{session_id}/messages", headers=nurse_headers).json()
        if m["role"] == "assistant"
    )

    response = client.patch(
        f"/sessions/{session_id}/messages/{assistant_message['id']}",
        json={"content": "   "},
        headers=examiner_headers,
    )

    assert response.status_code == 400
