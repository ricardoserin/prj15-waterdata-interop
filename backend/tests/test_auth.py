import re

from sqlalchemy import text

from app.core.security import password_policy_errors
from tests.conftest import audit_events_for, login


def test_login_ok_entrega_token_y_cookie_httponly(client):
    r = client.post("/api/auth/login", json={"username": "analista", "password": "Interop#2026"})
    assert r.status_code == 200
    assert r.json()["token_type"] == "bearer" and r.json()["expires_in"] == 900
    cookie = r.headers["set-cookie"]
    assert "interop_refresh=" in cookie and "HttpOnly" in cookie and "SameSite=strict" in cookie and "Path=/api/auth" in cookie


def test_login_acepta_correo_sin_distinguir_mayusculas(client):
    r = client.post("/api/auth/login", json={"username": "ANALISTA@example.org", "password": "Interop#2026"})
    assert r.status_code == 200


def test_me_devuelve_rol_y_permisos(client, tokens):
    r = client.get("/api/auth/me", headers=tokens["operador"])
    body = r.json()
    assert body["role"]["code"] == "operador"
    assert "sources:write" in body["permissions"] and "audit:read" not in body["permissions"]


def test_credenciales_invalidas_mensaje_generico_y_auditado(client, db):
    bad_user = client.post("/api/auth/login", json={"username": "noexiste", "password": "x"})
    bad_pass = client.post("/api/auth/login", json={"username": "analista", "password": "incorrecta"})
    assert bad_user.status_code == bad_pass.status_code == 401
    assert bad_user.json()["detail"] == bad_pass.json()["detail"]  # no revela si el usuario existe
    ev = audit_events_for(db, bad_pass.headers["x-request-id"])[0]
    assert ev["outcome"] == "denied" and ev["operation"] == "auth.login" and ev["note"] == "motivo=bad_password"
    assert ev["username"] == "analista" and ev["role"] == "analista"


def test_bloqueo_tras_cinco_intentos_y_desbloqueo(client, tokens, make_user, db):
    username, password = make_user("consulta")
    for _ in range(5):
        assert client.post("/api/auth/login", json={"username": username, "password": "mala"}).status_code == 401
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 401
    assert audit_events_for(db, r.headers["x-request-id"])[0]["note"] == "motivo=locked"
    uid = db.execute(text("SELECT id FROM app_user WHERE username=:u"), {"u": username}).scalar_one()
    assert client.post(f"/api/users/{uid}/unlock", headers=tokens["admin"]).status_code == 204
    assert client.post("/api/auth/login", json={"username": username, "password": password}).status_code == 200


def test_refresh_rota_y_detecta_reutilizacion(client, make_user):
    username, password = make_user("consulta")
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    first = r.cookies.get("interop_refresh")
    client.cookies.clear()
    r2 = client.post("/api/auth/refresh", cookies={"interop_refresh": first})
    assert r2.status_code == 200
    second = r2.cookies.get("interop_refresh")
    assert second and second != first
    client.cookies.clear()
    # Reutilizar el refresh ya rotado revoca todas las sesiones del usuario
    assert client.post("/api/auth/refresh", cookies={"interop_refresh": first}).status_code == 401
    client.cookies.clear()
    assert client.post("/api/auth/refresh", cookies={"interop_refresh": second}).status_code == 401
    token = r2.json()["access_token"]
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401
    client.cookies.clear()


def test_logout_invalida_token_de_acceso(client, make_user):
    username, password = make_user("consulta")
    h = login(client, username, password)
    assert client.post("/api/auth/logout", headers=h).status_code == 204
    assert client.get("/api/auth/me", headers=h).status_code == 401
    client.cookies.clear()


def test_token_manipulado_rechazado(client, tokens):
    tok = tokens["consulta"]["Authorization"].split()[1]
    head, payload, sig = tok.split(".")
    forged = f"{head}.{payload}.{sig[:-2]}AA"
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {forged}"}).status_code == 401


def test_recuperacion_de_contrasena_completa(client, tokens, make_user, db):
    username, password = make_user("consulta")
    r = client.post("/api/auth/password-reset/request", json={"email": f"{username}@example.org"})
    assert r.status_code == 202
    generic = client.post("/api/auth/password-reset/request", json={"email": "nadie@example.org"})
    assert generic.status_code == 202 and generic.json() == r.json()

    outbox = client.get("/api/admin/outbox", headers=tokens["admin"]).json()["items"]
    msg = next(m for m in outbox if m["to_address"] == f"{username}@example.org")
    token = re.search(r"token=([\w-]+)", msg["body"]).group(1)

    weak = client.post("/api/auth/password-reset/confirm", json={"token": token, "new_password": "corta"})
    assert weak.status_code == 422
    ok = client.post("/api/auth/password-reset/confirm", json={"token": token, "new_password": "NuevaClave#2027"})
    assert ok.status_code == 204
    again = client.post("/api/auth/password-reset/confirm", json={"token": token, "new_password": "OtraClave#2028"})
    assert again.status_code == 400  # un solo uso
    assert client.post("/api/auth/login", json={"username": username, "password": password}).status_code == 401
    assert client.post("/api/auth/login", json={"username": username, "password": "NuevaClave#2027"}).status_code == 200
    stored = db.execute(text("SELECT token_hash FROM password_reset_token ORDER BY created_at DESC LIMIT 1")).scalar_one()
    assert token not in stored and len(stored) == 64  # se guarda solo el hash


def test_cambio_de_contrasena_revoca_otras_sesiones(client, make_user):
    username, password = make_user("consulta")
    h1 = login(client, username, password)
    h2 = login(client, username, password)
    r = client.post("/api/auth/change-password", headers=h1, json={"current_password": password, "new_password": "Distinta#2026"})
    assert r.status_code == 204
    assert client.get("/api/auth/me", headers=h1).status_code == 200
    assert client.get("/api/auth/me", headers=h2).status_code == 401
    client.cookies.clear()


def test_contrasena_temporal_obliga_a_cambiarla(client, tokens, make_user, db):
    username, _ = make_user("analista")
    uid = db.execute(text("SELECT id FROM app_user WHERE username=:u"), {"u": username}).scalar_one()
    r = client.post(f"/api/users/{uid}/reset-password", headers=tokens["admin"], json={"temporary_password": "Temporal#2026"})
    assert r.status_code == 204
    h = login(client, username, "Temporal#2026")
    assert client.get("/api/auth/me", headers=h).json()["must_change_password"] is True
    assert client.get("/api/sources", headers=h).status_code == 403
    client.post("/api/auth/change-password", headers=h, json={"current_password": "Temporal#2026", "new_password": "Definitiva#2026"})
    assert client.get("/api/sources", headers=h).status_code == 200
    client.cookies.clear()


def test_politica_de_contrasenas():
    assert password_policy_errors("Interop#2026") == []
    assert password_policy_errors("corta1")
    assert password_policy_errors("sinNumerosAqui")
    assert password_policy_errors("1234567890")


def test_hash_argon2id_almacenado(db):
    h = db.execute(text("SELECT password_hash FROM app_user WHERE username='admin'")).scalar_one()
    assert h.startswith("$argon2id$")
