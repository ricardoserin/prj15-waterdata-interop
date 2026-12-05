"""Pruebas contra PostgreSQL + PostGIS reales (no SQLite): la bitácora, PostGIS y los CHECK dependen del motor.

Base de datos: TEST_DATABASE_URL (por defecto interop_test en localhost). Al iniciar la sesión se ejecuta
downgrade a base y upgrade a head, por lo que la migración se prueba en ambos sentidos en cada corrida.
"""

import os
import uuid

os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://interop:interop@localhost:5432/interop_test")
os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("LOG_LEVEL", "WARNING")
os.environ.setdefault("DEMO_PASSWORD", "Interop#2026")

import pytest  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from alembic import command  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.db.session import SessionLocal, engine  # noqa: E402

DEMO_PASSWORD = os.environ["DEMO_PASSWORD"]
ROLES = ("admin", "investigador", "analista", "operador", "auditor", "directivo", "consulta")


def _alembic_cfg() -> Config:
    here = os.path.dirname(os.path.dirname(__file__))
    cfg = Config(os.path.join(here, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(here, "alembic"))
    return cfg


@pytest.fixture(scope="session", autouse=True)
def database():
    assert "test" in get_settings().database_url, "Las pruebas deben usar una base de datos de prueba"
    cfg = _alembic_cfg()
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    from app.seed.run import run

    result = run()
    yield result
    engine.dispose()


@pytest.fixture
def db():
    with SessionLocal() as s:
        yield s


@pytest.fixture(scope="session")
def client():
    from app.main import app

    with TestClient(app) as c:
        yield c


def login(client: TestClient, username: str, password: str = DEMO_PASSWORD) -> dict[str, str]:
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="session")
def tokens(client) -> dict[str, dict[str, str]]:
    return {role: login(client, role) for role in ROLES}


@pytest.fixture
def make_user(client, tokens):
    """Crea un usuario desechable con el rol indicado y devuelve (username, password)."""

    def _make(role: str = "consulta", password: str = "Prueba#2026x") -> tuple[str, str]:
        username = f"t{uuid.uuid4().hex[:10]}"
        r = client.post(
            "/api/users",
            headers=tokens["admin"],
            json={
                "username": username,
                "email": f"{username}@example.org",
                "full_name": "Usuario de prueba",
                "role": role,
                "password": password,
                "must_change_password": False,
            },
        )
        assert r.status_code == 201, r.text
        return username, password

    return _make


def audit_events_for(db, request_id: str) -> list[dict]:
    rows = db.execute(text("SELECT * FROM audit_event WHERE request_id = :r ORDER BY id"), {"r": request_id}).mappings().all()
    return [dict(r) for r in rows]
