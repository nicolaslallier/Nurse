import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from app import auth, config, store

_PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


class _FakeSigningKey:
    def __init__(self, key):
        self.key = key


class _FakeJWKClient:
    def get_signing_key_from_jwt(self, token):
        return _FakeSigningKey(_PRIVATE_KEY.public_key())


def make_token(sub: str, username: str, roles: list[str]) -> str:
    """Sign a token locally with the fake keypair, shaped like a real
    Keycloak access token (same claims app/auth.py reads)."""
    return jwt.encode(
        {
            "sub": sub,
            "preferred_username": username,
            "realm_access": {"roles": roles},
            "iss": config.KEYCLOAK_ISSUER,
            "aud": [config.NURSE_CLIENT_ID, config.EXAMINER_CLIENT_ID],
        },
        _PRIVATE_KEY,
        algorithm="RS256",
    )


@pytest.fixture(scope="session", autouse=True)
def _init_db():
    store.init_db()
    yield
    store.close_db()


@pytest.fixture(autouse=True)
def _fake_keycloak(monkeypatch):
    """No real Keycloak in tests — monkeypatch the JWKS lookup to serve
    the locally-generated test key, the same seam pattern already used for
    faking lmstudio.chat_completion."""
    monkeypatch.setattr(auth, "_get_jwk_client", lambda: _FakeJWKClient())


@pytest.fixture(autouse=True)
def _clean_data():
    """Isolate each test on the shared "nurse" Postgres database.

    There's no per-test throwaway database (unlike the old tmp_path SQLite
    file), so tests truncate the real tables between runs instead.
    """
    with store._get_pool().connection() as conn:
        conn.execute("TRUNCATE TABLE messages, sessions RESTART IDENTITY CASCADE")
    yield


@pytest.fixture
def nurse_headers():
    return {"Authorization": f"Bearer {make_token('nurse-1', 'nurse.demo', ['nurse'])}"}


@pytest.fixture
def examiner_headers():
    return {"Authorization": f"Bearer {make_token('examiner-1', 'examiner.demo', ['examiner'])}"}


@pytest.fixture
def token_factory():
    """For tests that need extra identities beyond nurse_headers/examiner_headers.

    Importing `make_token` from this module directly (rather than via this
    fixture) re-executes conftest.py as a second module instance with its
    own _PRIVATE_KEY, which won't match the key _fake_keycloak actually
    serves — always go through this fixture instead.
    """
    return make_token
