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

# A single idempotent script (no separate migration framework) — safe to
# run on every startup. `messages` predates the `sessions` table and the
# auth work, so this is a real migration (ADD COLUMN IF NOT EXISTS +
# backfill + conditional ADD CONSTRAINT) rather than a plain
# CREATE TABLE IF NOT EXISTS, to avoid losing any pre-auth rows.
SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    session_id TEXT PRIMARY KEY,
    nurse_user_id TEXT NOT NULL,
    nurse_username TEXT NOT NULL,
    examiner_user_id TEXT,
    examiner_username TEXT,
    scenario_id TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE sessions ADD COLUMN IF NOT EXISTS paused BOOLEAN NOT NULL DEFAULT false;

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

ALTER TABLE messages ADD COLUMN IF NOT EXISTS corrected_by_user_id TEXT;
ALTER TABLE messages ADD COLUMN IF NOT EXISTS corrected_by_username TEXT;

-- Backfill a sessions row for any session_id that predates the sessions
-- table, so the FK below can be added without losing existing messages.
INSERT INTO sessions (session_id, nurse_user_id, nurse_username, created_at)
SELECT session_id, 'legacy', 'legacy', MIN(created_at)
FROM messages
GROUP BY session_id
ON CONFLICT (session_id) DO NOTHING;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'fk_messages_session'
    ) THEN
        ALTER TABLE messages
            ADD CONSTRAINT fk_messages_session
            FOREIGN KEY (session_id) REFERENCES sessions(session_id) ON DELETE CASCADE;
    END IF;
END $$;
"""

_pool: ConnectionPool | None = None


#  Arbitrary constant, just needs to be stable across the process/cluster.
_SCHEMA_LOCK_KEY = 727271


def _configure(conn: Any) -> None:
    """Ensure the schema exists on every pool connection, not just at startup.

    If the Postgres container gets restarted/recreated out from under a running
    backend (e.g. while iterating on the Infra stack), the pool reconnects but
    a fresh Postgres has no `messages` table — and nothing else re-runs the
    schema until the backend itself restarts. Running this on every new
    connection self-heals that case (CREATE ... IF NOT EXISTS is a no-op
    against an already-provisioned database).

    ConnectionPool opens several connections concurrently (min_size, or all
    at once on a mass reconnect), so without serialization multiple sessions
    can run this multi-statement DDL block at the same time and take
    AccessExclusiveLocks on `messages`/`sessions` in different orders —
    Postgres reports that as a deadlock. pg_advisory_xact_lock forces those
    connections to queue up instead; the lock auto-releases at commit.
    """
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (_SCHEMA_LOCK_KEY,))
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


def create_session(
    session_id: str, nurse_user_id: str, nurse_username: str, scenario_id: str | None
) -> dict[str, Any]:
    with _get_pool().connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                INSERT INTO sessions (session_id, nurse_user_id, nurse_username, scenario_id)
                VALUES (%s, %s, %s, %s)
                RETURNING session_id, nurse_user_id, nurse_username,
                          examiner_user_id, examiner_username, scenario_id, paused, created_at
                """,
                (session_id, nurse_user_id, nurse_username, scenario_id),
            )
            row = cur.fetchone()
    return _serialize(row)


def get_session(session_id: str) -> dict[str, Any] | None:
    with _get_pool().connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT session_id, nurse_user_id, nurse_username,
                       examiner_user_id, examiner_username, scenario_id, paused, created_at
                FROM sessions
                WHERE session_id = %s
                """,
                (session_id,),
            )
            row = cur.fetchone()
    return _serialize(row) if row is not None else None


def set_paused(session_id: str, paused: bool) -> dict[str, Any] | None:
    """Examiner pause/resume toggle. Blocks the nurse's /llm/chat calls while
    paused (checked in main.py) so the examiner can correct an AI turn
    without a new message racing in underneath them."""
    with _get_pool().connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                UPDATE sessions
                SET paused = %s
                WHERE session_id = %s
                RETURNING session_id, nurse_user_id, nurse_username,
                          examiner_user_id, examiner_username, scenario_id, paused, created_at
                """,
                (paused, session_id),
            )
            row = cur.fetchone()
    return _serialize(row) if row is not None else None


def claim_examiner(session_id: str, examiner_user_id: str, examiner_username: str) -> None:
    """First examiner to view/correct a session claims it — a single
    conditional UPDATE, so concurrent examiners racing on the same session
    can't both "win" (atomic, unlike update_message's app-level
    read-then-write original_content pattern)."""
    with _get_pool().connection() as conn:
        conn.execute(
            """
            UPDATE sessions
            SET examiner_user_id = %s, examiner_username = %s
            WHERE session_id = %s AND examiner_user_id IS NULL
            """,
            (examiner_user_id, examiner_username, session_id),
        )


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
                    s.session_id,
                    s.nurse_user_id,
                    s.nurse_username,
                    s.examiner_user_id,
                    s.examiner_username,
                    s.scenario_id,
                    s.paused,
                    s.created_at AS started_at,
                    COALESCE(MAX(m.created_at), s.created_at) AS last_activity,
                    COUNT(m.id) AS message_count
                FROM sessions s
                LEFT JOIN messages m ON m.session_id = s.session_id
                GROUP BY s.session_id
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
                SELECT id, role, content, original_content, corrected_at,
                       corrected_by_user_id, corrected_by_username, created_at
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
                SELECT id, role, content, original_content, corrected_at,
                       corrected_by_user_id, corrected_by_username, created_at
                FROM messages
                WHERE id = %s AND session_id = %s
                """,
                (message_id, session_id),
            )
            row = cur.fetchone()
    return _serialize(row) if row is not None else None


def update_message(
    session_id: str,
    message_id: int,
    content: str,
    corrected_by_user_id: str,
    corrected_by_username: str,
) -> dict[str, Any]:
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
                SET content = %s, original_content = %s, corrected_at = now(),
                    corrected_by_user_id = %s, corrected_by_username = %s
                WHERE id = %s
                """,
                (content, original, corrected_by_user_id, corrected_by_username, message_id),
            )
            cur.execute(
                """
                SELECT id, role, content, original_content, corrected_at,
                       corrected_by_user_id, corrected_by_username, created_at
                FROM messages
                WHERE id = %s
                """,
                (message_id,),
            )
            updated = cur.fetchone()
    return _serialize(updated)
