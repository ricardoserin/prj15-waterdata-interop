# Pruebas de humo de la aplicación: página de ingreso y panorama autenticado.
from __future__ import annotations

import os

import pytest
from streamlit.testing.v1 import AppTest

from core.api import Api, ApiError


def _api() -> Api:
    api = Api()
    api.login("admin", os.environ.get("DEMO_PASSWORD", "Interop#2026"))
    return api


def test_pagina_de_ingreso_sin_excepciones():
    at = AppTest.from_file("streamlit_app.py", default_timeout=30)
    at.run()
    assert not at.exception
    texto = " ".join(str(m.value) for m in at.markdown)
    assert "Datos ambientales que se pueden comparar" in texto
    assert len(at.text_input) >= 2


def test_api_smoke_endpoints():
    api = _api()
    summary = api.get("/api/dashboard/summary")
    assert summary["kpis"]["observations"] > 0
    assert "interpretation" in summary
    exceed = api.get("/api/dashboard/exceedances")
    assert exceed["rows"]
    ts = api.get("/api/dashboard/timeseries", {"variable": exceed["rows"][0]["code"]})
    assert ts["points"]


def test_eda_endpoints():
    api = _api()
    summary = api.get("/api/eda/summary")
    assert summary["n_observations"] > 0
    assert summary["variables"]
    assert "interpretation" in summary
    codes = [v["code"] for v in summary["variables"]]
    dist = api.get("/api/eda/distribution", {"variable": codes[0], "bins": 12})
    assert dist["bins"] and dist["stats"]["median"] is not None
    corr = api.get("/api/eda/correlation", {"variables": ",".join(codes[:3])})
    assert len(corr["matrix"]) == len(corr["codes"])
    assert corr["method"].startswith("Spearman")


def test_ml_dataset_y_registro():
    api = _api()
    preview = api.get("/api/ml/dataset")
    assert preview["n_rows"] > 500
    assert preview["n_positives"] > 20
    assert len(preview["features"]) >= 8
    assert preview["hash"]
    split = preview["split"]
    assert split["method"] == "cronológica 70/15/15"
    assert split["train"]["rows"] > 0 and split["val"]["rows"] > 0 and split["test"]["rows"] > 0
    registry = api.get("/api/ml/experiments", {"limit": 5})
    assert "items" in registry and "total" in registry


def test_ml_models_fichas():
    api = _api()
    models = api.get("/api/ml/models")
    names = [m["name"] for m in models]
    assert "Regresión logística" in names and "Random Forest" in names and "XGBoost" in names and "SVM" in names and "MLP" in names
    xgb = next(m for m in models if m["name"] == "XGBoost")
    assert xgb["defaults"]["learning_rate"] == 0.05
    assert "learning_rate" in xgb["space"] and "max_depth" in xgb["space"]


def test_ml_config_reproducible():
    api = _api()
    cfg = api.get("/api/ml/config")
    assert cfg["seed"] == 20251107
    assert cfg["split"]["train"] == 0.70 and cfg["split"]["val"] == 0.15
    assert "XGBoost" in cfg["models"]
    assert cfg["multicriteria"]["weights"]["ap"] == 0.6


def test_datasets_metadatos():
    api = _api()
    items = api.get("/api/datasets", {"limit": 100})["items"]
    assert len(items) >= 1
    d = items[0]
    original_title = d["title"]
    updated = api.patch(f"/api/datasets/{d['id']}", {"title": original_title + " · prueba"})
    assert updated["title"] == original_title + " · prueba"
    restored = api.patch(f"/api/datasets/{d['id']}", {"title": original_title})
    assert restored["title"] == original_title


def test_experimento_asincrono_con_progreso():
    api = _api()
    job = api.post("/api/ml/experiments", {"name": "prueba asíncrona", "origin": "all", "seed": 20251107})
    assert job["status"] == "running"
    assert job["progress_total"] >= 20
    detail = api.get(f"/api/ml/experiments/{job['id']}")
    assert detail["id"] == job["id"]
    assert detail["progress_total"] == job["progress_total"]
    assert detail["progress_current"] >= 0


def test_predict_experimento_inexistente():
    api = _api()
    with pytest.raises(ApiError) as exc:
        api.post("/api/ml/predict", {"experiment_id": "00000000-0000-0000-0000-000000000000", "features": {}})
    assert exc.value.status == 404


def test_optuna_lanzar_y_listar():
    api = _api()
    job = api.post("/api/ml/optuna", {"trials": 5, "seed": 20251107})
    assert job["id"]
    assert job["status"] in ("running", "completed", "failed")
    items = api.get("/api/ml/optuna")["items"]
    assert any(i["id"] == job["id"] for i in items)


def test_panorama_autenticado():
    api = _api()
    me = api.get("/api/auth/me")
    at = AppTest.from_file("streamlit_app.py", default_timeout=90)
    at.session_state["api"] = api
    at.session_state["me"] = me
    at.run()
    assert not at.exception, at.exception
    texto = " ".join(str(m.value) for m in at.markdown)
    assert "Panorama de la infraestructura" in texto
