"""SQLite-backed persistence for exam chat transcripts.

Every nurse/AI turn is written here so the examiner can watch a session live
and so the full transcript survives for later review, independent of any
in-memory state held by the frontends.
"""

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "nurse.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    original_content TEXT,
    corrected_at TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);
CREATE INDEX IF NOT EXISTS idx_messages_session_id ON messages(session_id);
"""


def _ensure_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    existing_columns = {row["name"] for row in conn.execute("PRAGMA table_info(messages)")}
    if "original_content" not in existing_columns:
        conn.execute("ALTER TABLE messages ADD COLUMN original_content TEXT")
    if "corrected_at" not in existing_columns:
        conn.execute("ALTER TABLE messages ADD COLUMN corrected_at TEXT")


@contextmanager
def _connect() -> Iterator[sqlite3.Connection]:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        _ensure_schema(conn)
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with _connect():
        pass


def save_message(session_id: str, role: str, content: str) -> None:
    with _connect() as conn:
        conn.execute(
            "INSERT INTO messages (session_id, role, content) VALUES (?, ?, ?)",
            (session_id, role, content),
        )


def list_sessions() -> list[dict[str, Any]]:
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT
                session_id,
                MIN(created_at) AS started_at,
                MAX(created_at) AS last_activity,
                COUNT(*) AS message_count
            FROM messages
            GROUP BY session_id
            ORDER BY last_activity DESC
            """
        ).fetchall()
    return [dict(row) for row in rows]


def get_messages(session_id: str) -> list[dict[str, Any]]:
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT id, role, content, original_content, corrected_at, created_at
            FROM messages
            WHERE session_id = ?
            ORDER BY id ASC
            """,
            (session_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def get_message(session_id: str, message_id: int) -> dict[str, Any] | None:
    with _connect() as conn:
        row = conn.execute(
            """
            SELECT id, role, content, original_content, corrected_at, created_at
            FROM messages
            WHERE id = ? AND session_id = ?
            """,
            (message_id, session_id),
        ).fetchone()
    return dict(row) if row is not None else None


def update_message(session_id: str, message_id: int, content: str) -> dict[str, Any]:
    """Overwrite a message's content with the examiner's correction.

    The pre-correction content is preserved in `original_content` (set once, on the
    first correction) so the audit trail survives repeated edits.
    """
    with _connect() as conn:
        row = conn.execute(
            "SELECT content, original_content FROM messages WHERE id = ? AND session_id = ?",
            (message_id, session_id),
        ).fetchone()
        original = row["original_content"] if row["original_content"] is not None else row["content"]
        conn.execute(
            """
            UPDATE messages
            SET content = ?, original_content = ?, corrected_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            WHERE id = ?
            """,
            (content, original, message_id),
        )
        updated = conn.execute(
            """
            SELECT id, role, content, original_content, corrected_at, created_at
            FROM messages
            WHERE id = ?
            """,
            (message_id,),
        ).fetchone()
    return dict(updated)
