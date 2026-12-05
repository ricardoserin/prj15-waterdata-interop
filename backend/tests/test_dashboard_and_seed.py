import math

import pandas as pd
import pytest
from sqlalchemy import text

from app.core.config import get_settings
from app.seed import catalog_data as cd
from app.seed.run import run
from app.seed.synthetic import checksum, generate
from app.services.interpretation import wilson_ci


# ---------------------------------------------------------------- semilla
def test_generador_reproducible():
    a, b = generate(123), generate(123)
    assert a.checksum == b.checksum
    pd.testing.assert_frame_equal(a.observations, b.observations)
    assert generate(124).checksum != a.checksum


def test_checksum_de_version_coincide_con_regeneracion(db):
    bundle = generate(get_settings().seed_random_state)
    stored = dict(db.execute(text("SELECT d.code, dv.checksum_sha256 FROM dataset_version dv JOIN dataset d ON d.id=dv.dataset_id")).all())
    water_codes = {s["code"] for s in cd.STATIONS}
    part = bundle.observations[bundle.observations["station_code"].isin(water_codes)].reset_index(drop=True)
    assert stored["SYN-ANA-CALIDAD-AGUA-LL"] == checksum(part)


def test_todo_lo_sintetico_esta_marcado(db):
    assert db.execute(text("SELECT count(*) FROM observation WHERE NOT is_synthetic")).scalar_one() == 0
    assert db.execute(text("SELECT bool_and(code LIKE 'SYN-%') AND bool_and(is_synthetic) FROM station")).scalar_one()
    titles = db.execute(text("SELECT title, origin FROM dataset")).all()
    assert all(t.startswith("[SINTÉTICO]") and o == "synthetic" for t, o in titles)


def test_semilla_idempotente(db):
    before = db.execute(
        text("SELECT (SELECT count(*) FROM observation), (SELECT count(*) FROM app_user), (SELECT count(*) FROM source)")
    ).one()
    result = run()
    after = db.execute(
        text("SELECT (SELECT count(*) FROM observation), (SELECT count(*) FROM app_user), (SELECT count(*) FROM source)")
    ).one()
    assert tuple(before) == tuple(after)
    assert result["users"] == [] and "skipped" in result["synthetic"]


def test_valores_dentro_de_rangos_fisicos(db):
    bad = db.execute(
        text("""
        SELECT count(*) FROM observation o JOIN variable v ON v.id=o.variable_id
        WHERE o.value < v.valid_min OR o.value > v.valid_max""")
    ).scalar_one()
    assert bad == 0


# ---------------------------------------------------------------- dashboard
def test_resumen_consistente_con_sql(client, tokens, db):
    k = client.get("/api/dashboard/summary", headers=tokens["directivo"]).json()["kpis"]
    n = db.execute(text("SELECT count(*) FROM observation")).scalar_one()
    assert k["observations"] == n and k["synthetic_share"] == 1.0 and k["lineage_coverage"] == 1.0
    assert k["sources"] == db.execute(text("SELECT count(*) FROM source")).scalar_one()


def test_excedencias_coinciden_con_calculo_independiente(client, tokens):
    api = {r["code"]: r for r in client.get("/api/dashboard/exceedances", headers=tokens["analista"]).json()["rows"]}
    df = generate(get_settings().seed_random_state).observations
    for v in cd.VARIABLES:
        if v["eca_min"] is None and v["eca_max"] is None:
            assert v["code"] not in api
            continue
        s = df[df["variable_code"] == v["code"]]["value"]
        exc = pd.Series(False, index=s.index)
        if v["eca_min"] is not None:
            exc |= s < v["eca_min"]
        if v["eca_max"] is not None:
            exc |= s > v["eca_max"]
        assert api[v["code"]]["n"] == len(s)
        assert api[v["code"]]["exceedances"] == int(exc.sum()), v["code"]


def test_toda_figura_trae_interpretacion_completa(client, tokens):
    h = tokens["investigador"]
    for path, params in [
        ("/api/dashboard/summary", {}),
        ("/api/dashboard/timeseries", {"variable": "AS", "station": "SYN-CA-MOC-01"}),
        ("/api/dashboard/exceedances", {}),
        ("/api/dashboard/map", {"variable": "CTT"}),
    ]:
        it = client.get(path, headers=h, params=params).json()["interpretation"]
        assert it["resumen"] and it["significado"] and it["hallazgos"] and it["limitaciones"]
        assert any("SINTÉTICOS" in lim for lim in it["limitaciones"]), path


def test_serie_temporal_con_tendencia(client, tokens):
    r = client.get("/api/dashboard/timeseries", headers=tokens["analista"], params={"variable": "PRECIP", "station": "SYN-MET-OTU"}).json()
    assert len(r["points"]) > 100 and r["trend"]["method"].startswith("Mann-Kendall")
    assert r["seasonality"]["max_month"] in {"enero", "febrero", "marzo"}  # régimen de lluvias de la sierra
    assert client.get("/api/dashboard/timeseries", headers=tokens["analista"], params={"variable": "NOPE"}).status_code == 404


def test_mapa_filtra_estaciones_por_tipo_de_variable(client, tokens):
    water = client.get("/api/dashboard/map", headers=tokens["analista"], params={"variable": "AS"}).json()["stations"]
    met = client.get("/api/dashboard/map", headers=tokens["analista"], params={"variable": "PRECIP"}).json()["stations"]
    assert all(s["station_type"] == "calidad_agua" for s in water) and len(water) == 11
    assert all(s["station_type"] == "meteorologica" and s["exceedance_rate"] is None for s in met) and len(met) == 4


def test_filtro_por_origen_real_vacio(client, tokens):
    k = client.get("/api/dashboard/summary", headers=tokens["analista"], params={"origin": "real"}).json()
    assert k["kpis"]["observations"] == 0


@pytest.mark.parametrize("k,n,lo,hi", [(0, 10, 0.0, 0.2775), (5, 10, 0.2366, 0.7634), (47, 1158, 0.0307, 0.0536)])
def test_intervalo_wilson(k, n, lo, hi):
    a, b = wilson_ci(k, n)
    assert math.isclose(a, lo, abs_tol=1e-3) and math.isclose(b, hi, abs_tol=1e-3)
