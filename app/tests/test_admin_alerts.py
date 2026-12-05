# M13/M15 · Administración y alertas.
from __future__ import annotations

import os

import pytest

from core.api import Api, ApiError


def _api(user: str = "admin") -> Api:
    api = Api()
    api.login(user, os.environ.get("DEMO_PASSWORD", "Interop#2026"))
    return api


def test_admin_status_y_settings():
    api = _api()
    status = api.get("/api/admin/status")
    assert status["counts"]["observations"] > 0
    assert status["migration"]
    settings = api.get("/api/admin/settings")
    keys = [s["key"] for s in settings["items"]]
    assert "audit.retention_days" in keys
    # Actualización idempotente del umbral de alertas (mismo valor por defecto).
    updated = api.put("/api/admin/settings/alerts.thresholds", {"value": {"rejected_ratio": 0.1, "min_rows": 20, "exceedance_rate": 0.2}})
    assert updated["key"] == "alerts.thresholds"
    assert updated["value"]["exceedance_rate"] == 0.2


def test_admin_solo_administrador():
    api = _api("analista")
    with pytest.raises(ApiError) as exc:
        api.get("/api/admin/status")
    assert exc.value.status == 403


def test_alerta_ciclo_completo():
    api = _api()
    result = api.post("/api/alerts/evaluate")
    assert "created" in result and "thresholds" in result
    listing = api.get("/api/alerts", {"status": "open"})
    assert listing["total"] >= 0
    if not listing["items"]:
        return
    alert = listing["items"][0]
    ack = api.post(f"/api/alerts/{alert['id']}/ack")
    assert ack["status"] == "ack"
    closed = api.post(f"/api/alerts/{alert['id']}/close", {"note": "Prueba automática"})
    assert closed["status"] == "closed"
    assert closed["closed_note"] == "Prueba automática"


def test_alertas_requieren_permiso():
    api = _api("consulta")
    with pytest.raises(ApiError) as exc:
        api.get("/api/alerts", {"status": "open"})
    assert exc.value.status == 403
