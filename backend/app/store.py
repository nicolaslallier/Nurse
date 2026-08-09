"""PostgreSQL-backed persistence for exam chat transcripts.

Every nurse/AI turn is written here so the examiner can watch a session live
and so the full transcript survives for later review, independent of any
in-memory state held by the frontends. The database lives on the shared
Postgres cluster in the Infra repo (database/role "nurse" — see
app/config.py for connection settings), not in this repo.
"""

from datetime import datetime
from typing import Any

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    id BIGSERIAL PRIMARY KEY,
    session_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    original_content TEXT,
    corrected_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_messages_session_id ON messages(session_id);
"""

_pool: ConnectionPool | None = None


def _configure(conn: Any) -> None:
    """Ensure the schema exists on every pool connection, not just at startup.

    If the Postgres container gets restarted/recreated out from under a running
    backend (e.g. while iterating on the Infra stack), the pool reconnects but
    a fresh Postgres has no `messages` table — and nothing else re-runs the
    schema until the backend itself restarts. Running this on every new
    connection self-heals that case (CREATE ... IF NOT EXISTS is a no-op
    against an already-provisioned database).
    """
    conn.execute(SCHEMA)
    conn.commit()


def _get_pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        _pool = ConnectionPool(config.DATABASE_URL, open=True, configure=_configure)
    return _pool


def init_db() -> None:
    _get_pool()


def close_db() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


def _serialize(row: dict[str, Any]) -> dict[str, Any]:
    return {
        key: value.isoformat() if isinstance(value, datetime) else value
        for key, value in row.items()
    }


def save_message(session_id: str, role: str, content: str) -> None:
    with _get_pool().connection() as conn:
        conn.execute(
            "INSERT INTO messages (session_id, role, content) VALUES (%s, %s, %s)",
            (session_id, role, content),
        )


def list_sessions() -> list[dict[str, Any]]:
    with _get_pool().connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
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
            )
            rows = cur.fetchall()
    return [_serialize(row) for row in rows]


def get_messages(session_id: str) -> list[dict[str, Any]]:
    with _get_pool().connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT id, role, content, original_content, corrected_at, created_at
                FROM messages
                WHERE session_id = %s
                ORDER BY id ASC
                """,
                (session_id,),
            )
            rows = cur.fetchall()
    return [_serialize(row) for row in rows]


def get_message(session_id: str, message_id: int) -> dict[str, Any] | None:
    with _get_pool().connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT id, role, content, original_content, corrected_at, created_at
                FROM messages
                WHERE id = %s AND session_id = %s
                """,
                (message_id, session_id),
            )
            row = cur.fetchone()
    return _serialize(row) if row is not None else None


def update_message(session_id: str, message_id: int, content: str) -> dict[str, Any]:
    """Overwrite a message's content with the examiner's correction.

    The pre-correction content is preserved in `original_content` (set once, on the
    first correction) so the audit trail survives repeated edits.
    """
    with _get_pool().connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT content, original_content FROM messages WHERE id = %s AND session_id = %s",
                (message_id, session_id),
            )
            row = cur.fetchone()
            original = row["original_content"] if row["original_content"] is not None else row["content"]
            cur.execute(
                """
                UPDATE messages
                SET content = %s, original_content = %s, corrected_at = now()
                WHERE id = %s
                """,
                (content, original, message_id),
            )
            cur.execute(
                """
                SELECT id, role, content, original_content, corrected_at, created_at
                FROM messages
                WHERE id = %s
                """,
                (message_id,),
            )
            updated = cur.fetchone()
    return _serialize(updated)
