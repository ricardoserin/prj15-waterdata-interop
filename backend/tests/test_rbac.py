import pytest
from sqlalchemy import text

from app.rbac import ALL_CODES, ROLES
from tests.conftest import ROLES as ROLE_CODES
from tests.conftest import audit_events_for

NEW_SOURCE = {"name": "Fuente de prueba RBAC", "institution": "Institución X", "access_type": "carga_manual"}

# (método, ruta, cuerpo, roles con acceso, código esperado si tiene acceso)
MATRIX = [
    ("GET", "/api/users", None, {"admin", "auditor"}, 200),
    ("GET", "/api/roles", None, {"admin", "auditor"}, 200),
    ("GET", "/api/sources", None, set(ROLE_CODES), 200),
    ("GET", "/api/stations", None, set(ROLE_CODES), 200),
    ("GET", "/api/observations?limit=1", None, set(ROLE_CODES), 200),
    ("GET", "/api/dashboard/summary", None, set(ROLE_CODES), 200),
    ("GET", "/api/audit/events?limit=1", None, {"admin", "auditor"}, 200),
    ("GET", "/api/audit/events/export.csv?module=M01", None, {"admin", "auditor"}, 200),
    ("POST", "/api/audit/verify", None, {"admin", "auditor"}, 200),
    ("GET", "/api/admin/outbox", None, {"admin"}, 200),
]


@pytest.mark.parametrize("method,path,body,allowed,ok_status", MATRIX)
@pytest.mark.parametrize("role", ROLE_CODES)
def test_matriz_de_acceso(client, tokens, role, method, path, body, allowed, ok_status):
    r = client.request(method, path, headers=tokens[role], json=body)
    expected = ok_status if role in allowed else 403
    assert r.status_code == expected, f"{role} {method} {path}: {r.status_code}"


@pytest.mark.parametrize("role", ROLE_CODES)
def test_crear_fuente_solo_admin_y_operador(client, tokens, role):
    code = f"RBAC_{role.upper()}"
    r = client.post("/api/sources", headers=tokens[role], json={**NEW_SOURCE, "code": code})
    assert r.status_code == (201 if role in {"admin", "operador"} else 403)


def test_sin_token_es_401(client):
    assert client.get("/api/sources").status_code == 401
    assert client.get("/api/dashboard/summary").status_code == 401


def test_denegacion_queda_en_bitacora(client, tokens, db):
    r = client.get("/api/users", headers=tokens["consulta"])
    ev = audit_events_for(db, r.headers["x-request-id"])
    assert len(ev) == 1
    assert ev[0]["outcome"] == "denied" and ev[0]["status_code"] == 403 and ev[0]["username"] == "consulta"
    assert ev[0]["module"] == "M01" and ev[0]["operation"] == "user.list"


def test_roles_definidos_coinciden_con_catalogo(client, tokens):
    roles = {r["code"]: {p["code"] for p in r["permissions"]} for r in client.get("/api/roles", headers=tokens["admin"]).json()}
    assert roles["admin"] == set(ALL_CODES)
    for r in ROLES:
        assert roles[r.code] == set(r.permissions)


def test_auditor_no_puede_escribir(client, tokens):
    perms = set(client.get("/api/auth/me", headers=tokens["auditor"]).json()["permissions"])
    assert not {p for p in perms if p.endswith((":write", ":manage", ":import", ":train", ":config"))}


def test_admin_no_puede_quitarse_gestion_de_roles(client, tokens):
    r = client.put("/api/roles/admin/permissions", headers=tokens["admin"], json={"permissions": ["users:read"]})
    assert r.status_code == 409


def test_cambio_de_permisos_aplica_de_inmediato(client, tokens, make_user):
    from tests.conftest import login

    username, password = make_user("directivo")
    h = login(client, username, password)
    original = [
        p["code"]
        for p in next(r for r in client.get("/api/roles", headers=tokens["admin"]).json() if r["code"] == "directivo")["permissions"]
    ]
    assert client.get("/api/sources", headers=h).status_code == 200
    reduced = [p for p in original if p != "sources:read"]
    r = client.put("/api/roles/directivo/permissions", headers=tokens["admin"], json={"permissions": reduced})
    assert r.status_code == 200 and r.headers["x-request-id"]
    assert client.get("/api/sources", headers=h).status_code == 403
    client.put("/api/roles/directivo/permissions", headers=tokens["admin"], json={"permissions": original})
    assert client.get("/api/sources", headers=h).status_code == 200
    client.cookies.clear()


def test_no_se_puede_desactivar_el_ultimo_admin_ni_a_si_mismo(client, tokens, db):
    admin_id = db.execute(text("SELECT id FROM app_user WHERE username='admin'")).scalar_one()
    r = client.patch(f"/api/users/{admin_id}", headers=tokens["admin"], json={"is_active": False})
    assert r.status_code == 409
    r = client.patch(f"/api/users/{admin_id}", headers=tokens["admin"], json={"role": "consulta"})
    assert r.status_code == 409


def test_desactivar_usuario_revoca_sesiones(client, tokens, make_user, db):
    from tests.conftest import login

    username, password = make_user("analista")
    h = login(client, username, password)
    uid = db.execute(text("SELECT id FROM app_user WHERE username=:u"), {"u": username}).scalar_one()
    assert client.patch(f"/api/users/{uid}", headers=tokens["admin"], json={"is_active": False}).status_code == 200
    assert client.get("/api/auth/me", headers=h).status_code == 401
    assert client.post("/api/auth/login", json={"username": username, "password": password}).status_code == 401
    client.cookies.clear()
