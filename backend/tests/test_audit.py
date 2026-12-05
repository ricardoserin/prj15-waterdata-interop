import csv
import io

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.db.session import engine
from app.services.audit import GENESIS_HASH, compute_hash, diff, redact
from tests.conftest import audit_events_for


def test_operacion_registra_campos_minimos(client, tokens, db):
    r = client.post(
        "/api/sources",
        headers={**tokens["operador"], "X-Correlation-ID": "lote-42"},
        json={"code": "AUD_TEST", "name": "Fuente auditada", "institution": "Inst", "access_type": "api"},
    )
    assert r.status_code == 201
    assert r.headers["x-correlation-id"] == "lote-42"
    ev = audit_events_for(db, r.headers["x-request-id"])[0]
    assert ev["event_id"] and ev["started_at"].tzinfo is not None and ev["finished_at"] >= ev["started_at"]
    assert (ev["username"], ev["role"], ev["module"], ev["operation"]) == ("operador", "operador", "M02", "source.create")
    assert ev["outcome"] == "success" and ev["status_code"] == 201
    assert ev["resource_type"] == "source" and ev["resource_id"] == str(r.json()["id"])
    assert ev["correlation_id"] == "lote-42" and ev["changes"]["code"] == "AUD_TEST"
    assert len(ev["hash"]) == 64 and len(ev["prev_hash"]) == 64


def test_correlation_id_invalido_se_reemplaza(client, tokens):
    r = client.get("/api/sources", headers={**tokens["consulta"], "X-Correlation-ID": "<script>"})
    assert r.headers["x-correlation-id"] == r.headers["x-request-id"]


def test_actualizacion_guarda_diferencias(client, tokens, db):
    src = client.post(
        "/api/sources", headers=tokens["operador"], json={"code": "AUD_DIFF", "name": "Antes", "institution": "Inst", "access_type": "api"}
    ).json()
    r = client.patch(f"/api/sources/{src['id']}", headers=tokens["operador"], json={"name": "Después", "verification_status": "verificada"})
    assert r.status_code == 200 and r.json()["verified_at"] is not None
    ch = audit_events_for(db, r.headers["x-request-id"])[0]["changes"]
    assert ch["name"] == {"old": "Antes", "new": "Después"}
    assert ch["verification_status"]["new"] == "verificada" and "institution" not in ch


def test_secretos_nunca_se_almacenan(client, tokens, db):
    r = client.post(
        "/api/users",
        headers=tokens["admin"],
        json={
            "username": "secreto1",
            "email": "secreto1@example.org",
            "full_name": "Usuario secreto",
            "role": "consulta",
            "password": "NoDebeVerse#123",
        },
    )
    assert r.status_code == 201
    rows = db.execute(text("SELECT changes::text, coalesce(note,'') FROM audit_event")).all()
    assert all("NoDebeVerse" not in (c or "") + n for c, n in rows)
    assert redact({"password": "x", "nested": {"api_key": "k", "ok": 1}, "list": [{"token": "t"}]}) == {
        "password": "***",
        "nested": {"api_key": "***", "ok": 1},
        "list": [{"token": "***"}],
    }
    assert diff({"password_hash": "a"}, {"password_hash": "b"}) == {"password_hash": "***"}


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE audit_event SET operation = 'x' WHERE id = (SELECT min(id) FROM audit_event)",
        "DELETE FROM audit_event WHERE id = (SELECT min(id) FROM audit_event)",
        "TRUNCATE audit_event",
    ],
)
def test_bitacora_es_inmutable(sql):
    with engine.connect() as conn, pytest.raises(DBAPIError, match="solo inserción"):
        conn.execute(text(sql))


def test_cadena_integra_y_detecta_manipulacion(client, tokens, db):
    ok = client.post("/api/audit/verify", headers=tokens["auditor"]).json()
    assert ok["ok"] and ok["checked"] > 0 and ok["anchored_at_genesis"]

    target = db.execute(text("SELECT id, operation FROM audit_event ORDER BY id OFFSET 2 LIMIT 1")).one()
    # Simula un atacante con privilegios de dueño de la tabla que desactiva el trigger.
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE audit_event DISABLE TRIGGER trg_audit_event_immutable"))
        conn.execute(text("UPDATE audit_event SET operation = 'alterado' WHERE id = :i"), {"i": target.id})
        conn.execute(text("ALTER TABLE audit_event ENABLE TRIGGER trg_audit_event_immutable"))
    try:
        bad = client.post("/api/audit/verify", headers=tokens["auditor"]).json()
        assert bad["ok"] is False and bad["first_broken_id"] == target.id
    finally:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE audit_event DISABLE TRIGGER trg_audit_event_immutable"))
            conn.execute(text("UPDATE audit_event SET operation = :o WHERE id = :i"), {"o": target.operation, "i": target.id})
            conn.execute(text("ALTER TABLE audit_event ENABLE TRIGGER trg_audit_event_immutable"))
    assert client.post("/api/audit/verify", headers=tokens["auditor"]).json()["ok"]


def test_hash_determinista():
    fields = {"operation": "x", "module": "M01"}
    assert compute_hash(GENESIS_HASH, fields) == compute_hash(GENESIS_HASH, dict(reversed(list(fields.items()))))
    assert compute_hash(GENESIS_HASH, fields) != compute_hash("1" * 64, fields)


def test_depuracion_por_retencion_conserva_cadena_verificable(client, tokens, db):
    first = db.execute(text("SELECT id, started_at FROM audit_event ORDER BY id LIMIT 1")).one()
    with engine.begin() as conn:
        n = conn.execute(text("SELECT audit_purge(:c + interval '1 microsecond')"), {"c": first.started_at}).scalar_one()
    assert n >= 1
    r = client.post("/api/audit/verify", headers=tokens["auditor"]).json()
    assert r["ok"] and r["anchored_at_genesis"] is False
    # Fuera de audit_purge() el DELETE sigue bloqueado
    with engine.connect() as conn, pytest.raises(DBAPIError):
        conn.execute(text("DELETE FROM audit_event"))


def test_filtros_y_exportacion_csv(client, tokens):
    r = client.get("/api/audit/events", headers=tokens["auditor"], params={"module": "M02", "outcome": "success", "limit": 5})
    items = r.json()["items"]
    assert items and all(i["module"] == "M02" and i["outcome"] == "success" for i in items)
    csv_r = client.get("/api/audit/events/export.csv", headers=tokens["auditor"], params={"module": "M02"})
    assert csv_r.headers["content-type"].startswith("text/csv")
    rows = list(csv.DictReader(io.StringIO(csv_r.text.lstrip("﻿"))))
    assert rows and {"event_id", "username", "operation", "hash"} <= set(rows[0])


def test_consulta_de_bitacora_se_audita(client, tokens, db):
    r = client.get("/api/audit/events", headers=tokens["auditor"], params={"limit": 1})
    ev = audit_events_for(db, r.headers["x-request-id"])
    assert ev and ev[0]["operation"] == "audit.query"
