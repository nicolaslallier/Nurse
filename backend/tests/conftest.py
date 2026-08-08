import pytest

from app import store


@pytest.fixture(scope="session", autouse=True)
def _init_db():
    store.init_db()
    yield
    store.close_db()


@pytest.fixture(autouse=True)
def _clean_messages():
    """Isolate each test on the shared "nurse" Postgres database.

    There's no per-test throwaway database (unlike the old tmp_path SQLite
    file), so tests truncate the real table between runs instead.
    """
    with store._get_pool().connection() as conn:
        conn.execute("TRUNCATE TABLE messages RESTART IDENTITY")
    yield
