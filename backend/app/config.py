import os
from pathlib import Path

from dotenv import load_dotenv

# Loads backend/.env when running locally (`poetry run uvicorn ...`); a
# no-op under docker-compose, which injects these as real environment
# variables instead. python-dotenv never overwrites vars already set.
load_dotenv(Path(__file__).resolve().parent.parent / ".env")

LM_STUDIO_BASE_URL = os.environ.get("LM_STUDIO_BASE_URL", "http://127.0.0.1:1234/v1")
LM_STUDIO_MODEL = os.environ.get("LM_STUDIO_MODEL", "google/gemma-4-26b-a4b-qat")

# The nurse database lives on the shared Postgres cluster in the Infra repo
# (see /Users/nicolaslallier/Claude/Infra), provisioned there under the
# database/role "nurse" via postgres/initdb/10-provision-apps.sh. Defaults
# below target the host-facing NGINX passthrough (127.0.0.1:5432) used when
# running the backend directly with `poetry run uvicorn`; docker-compose.yml
# overrides DB_HOST to the "postgres" service name once the backend
# container joins the shared infra-net network.
DB_HOST = os.environ.get("NURSE_DB_HOST", "localhost")
DB_PORT = os.environ.get("NURSE_DB_PORT", "5432")
DB_NAME = os.environ.get("NURSE_DB_NAME", "nurse")
DB_USER = os.environ.get("NURSE_DB_USER", "nurse")
DB_PASSWORD = os.environ.get("NURSE_DB_PASSWORD", "")

DATABASE_URL = (
    f"postgresql://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"
)

# Keycloak/OIDC — the shared instance in the sibling Infra repo (realm
# "nurse", see /Users/nicolaslallier/Claude/Infra/keycloak/realm-import).
# KEYCLOAK_ISSUER is compared against the `iss` claim baked into every
# token Keycloak issues, so it stays at the public hostname in every
# environment regardless of how *this* backend actually reaches Keycloak.
# KEYCLOAK_JWKS_URL, like DB_HOST above, defaults to the NGINX-fronted
# public hostname for local `poetry run uvicorn` dev, and is overridden to
# the internal service name once the backend container joins infra-net
# (see docker-compose.yml).
KEYCLOAK_REALM = os.environ.get("KEYCLOAK_REALM", "nurse")
KEYCLOAK_ISSUER = os.environ.get(
    "KEYCLOAK_ISSUER", f"https://keycloak.famillelallier.net/realms/{KEYCLOAK_REALM}"
)
KEYCLOAK_JWKS_URL = os.environ.get(
    "KEYCLOAK_JWKS_URL",
    f"https://keycloak.famillelallier.net/realms/{KEYCLOAK_REALM}/protocol/openid-connect/certs",
)
NURSE_CLIENT_ID = os.environ.get("NURSE_CLIENT_ID", "nurse-frontend")
EXAMINER_CLIENT_ID = os.environ.get("EXAMINER_CLIENT_ID", "examiner-frontend")
