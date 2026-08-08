"""JWT verification against the shared Keycloak instance (Infra repo,
realm "nurse"). This backend is a resource server, not a registered
Keycloak client — it validates access tokens issued to the two frontend
SPA clients (nurse-frontend, examiner-frontend) via Keycloak's JWKS.
"""

from typing import Any

import jwt
from fastapi import Depends, Header, HTTPException
from pydantic import BaseModel

from app import config

_jwk_client: jwt.PyJWKClient | None = None


def _get_jwk_client() -> jwt.PyJWKClient:
    """Lazily-built singleton, mirroring store._get_pool(). Kept as a
    standalone module function (not inlined) so tests can monkeypatch it
    wholesale instead of hitting a real Keycloak."""
    global _jwk_client
    if _jwk_client is None:
        _jwk_client = jwt.PyJWKClient(config.KEYCLOAK_JWKS_URL, cache_keys=True)
    return _jwk_client


class CurrentUser(BaseModel):
    sub: str
    username: str
    roles: list[str]


def get_current_user(authorization: str | None = Header(default=None)) -> CurrentUser:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="missing bearer token")
    token = authorization.removeprefix("Bearer ").strip()

    try:
        signing_key = _get_jwk_client().get_signing_key_from_jwt(token).key
        claims: dict[str, Any] = jwt.decode(
            token,
            signing_key,
            algorithms=["RS256"],
            issuer=config.KEYCLOAK_ISSUER,
            audience=[config.NURSE_CLIENT_ID, config.EXAMINER_CLIENT_ID],
        )
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=401, detail=f"invalid token: {exc}") from exc

    roles = claims.get("realm_access", {}).get("roles", [])
    return CurrentUser(
        sub=claims["sub"],
        username=claims.get("preferred_username", claims["sub"]),
        roles=roles,
    )


def require_role(role: str):
    def _dependency(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if role not in user.roles:
            raise HTTPException(status_code=403, detail=f"requires role '{role}'")
        return user

    return _dependency


get_nurse_user = require_role("nurse")
get_examiner_user = require_role("examiner")
