# Figuras: se generan en PNG 600 dpi, SVG y PDF sin depender del navegador.
from __future__ import annotations

from core import charts

TS = {
    "variable": {"code": "DBO5", "name": "Demanda bioquímica de oxígeno", "canonical_unit": "mg/L", "eca_max": 15.0, "eca_min": None},
    "points": [
        {"month": f"2024-{m:02d}", "mean": 10 + m, "min": 5 + m, "max": 20 + m, "n": 30, "exceeds": m > 6, "synthetic": True}
        for m in range(1, 13)
    ],
    "trend": {"tau": 0.42, "p_value": 0.03, "slope_per_year": 0.75, "method": "Mann-Kendall"},
    "_station": "SYN-01",
}

EXC = {
    "rows": [
        {"code": "DBO5", "name": "DBO5", "unit": "mg/L", "eca_min": None, "eca_max": 15.0, "n": 1200, "exceedances": 84, "rate": 0.07, "ci_low": 0.056, "ci_high": 0.086},
        {"code": "PH", "name": "pH", "unit": "pH", "eca_min": 6.5, "eca_max": 8.5, "n": 900, "exceedances": 3, "rate": 0.0033, "ci_low": 0.001, "ci_high": 0.0097},
    ],
    "interpretation": {"resumen": "Prueba.", "hallazgos": [], "significado": "", "limitaciones": []},
}

MAP = {
    "variable": {"code": "DBO5", "name": "DBO5", "canonical_unit": "mg/L"},
    "stations": [
        {"code": "SYN-01", "name": "Estación 1", "latitude": -12.1, "longitude": -77.0, "basin": "Rímac", "exceedance_rate": 0.12, "n": 120},
        {"code": "SYN-02", "name": "Estación 2", "latitude": -13.5, "longitude": -71.9, "basin": "Urubamba", "exceedance_rate": 0.0, "n": 80},
        {"code": "SYN-03", "name": "Estación 3", "latitude": -16.4, "longitude": -71.5, "basin": "Chili", "exceedance_rate": None, "n": 0},
    ],
}


def test_timeseries_tres_formatos():
    exp = charts.save_all(charts.timeseries(TS))
    assert exp["png"][:8] == b"\x89PNG\r\n\x1a\n"
    assert exp["svg"][:5] == b"<?xml"
    assert b"<svg" in exp["svg"]
    assert exp["pdf"][:4] == b"%PDF"
    assert len(exp["png"]) > 20_000


def test_exceedances_y_mapa():
    for payload, kind in ((EXC, "excedances"), (MAP, "map")):
        fig = charts.exceedances(payload) if kind == "excedances" else charts.station_map(payload)
        exp = charts.save_all(fig)
        assert exp["png"][:4] == b"\x89PNG"
        assert exp["pdf"][:4] == b"%PDF"


def test_figura_sin_datos_no_falla():
    empty = {"variable": {"code": "X", "name": "X", "canonical_unit": "u", "eca_min": None, "eca_max": None}, "points": []}
    fig = charts.timeseries(empty)
    exp = charts.save_all(fig)
    assert exp["png"][:4] == b"\x89PNG"


def test_png_es_alta_resolucion():
    from io import BytesIO

    from PIL import Image

    exp = charts.save_all(charts.timeseries(TS))
    width, _ = Image.open(BytesIO(exp["png"])).size
    assert width > 4000  # 600 dpi sobre ~9 pulgadas


HIST = {
    "variable": {"code": "DBO5", "name": "Demanda bioquímica de oxígeno", "unit": "mg/L", "eca_min": None, "eca_max": 15.0},
    "bins": [{"low": i, "high": i + 1, "count": 10 + i} for i in range(20)],
    "n": 300,
    "stats": {"min": 0.5, "p25": 3.0, "median": 6.0, "p75": 9.0, "max": 22.0, "mean": 7.1, "sd": 3.2, "iqr_low": -3.0, "iqr_high": 15.0},
    "outliers_total": 7,
    "outliers": [],
    "exceedances": 12,
}

CORR = {
    "codes": ["DBO5", "PH", "OD", "CE"],
    "matrix": [[1.0, -0.4, 0.6, 0.2], [-0.4, 1.0, 0.1, -0.2], [0.6, 0.1, 1.0, 0.3], [0.2, -0.2, 0.3, 1.0]],
    "pairs": [],
    "method": "Spearman",
}


def test_histograma_y_correlacion():
    for fig in (charts.histogram(HIST), charts.correlation_heatmap(CORR)):
        exp = charts.save_all(fig)
        assert exp["png"][:4] == b"\x89PNG"
        assert exp["pdf"][:4] == b"%PDF"


def test_correlacion_vacia_no_falla():
    exp = charts.save_all(charts.correlation_heatmap({"codes": [], "matrix": [], "pairs": []}))
    assert exp["png"][:4] == b"\x89PNG"


EXPL_RESULT = {
    "explanations": {
        "permutation": [{"feature": "DBO5", "mean": 0.12, "std": 0.02}, {"feature": "CE", "mean": -0.01, "std": 0.01}],
        "pdp": [{"feature": "DBO5", "grid": [0.0, 1.0, 2.0], "values": [0.2, 0.3, 0.5]}],
    }
}


def test_permutacion_y_pdp():
    for fig in (charts.permutation_bar(EXPL_RESULT), charts.pdp_curves(EXPL_RESULT)):
        exp = charts.save_all(fig)
        assert exp["png"][:4] == b"\x89PNG"
        assert exp["pdf"][:4] == b"%PDF"


def test_permutacion_vacia_no_falla():
    exp = charts.save_all(charts.permutation_bar({}))
    assert exp["png"][:4] == b"\x89PNG"


OPTUNA_RESULT = {
    "tuning": {
        "trials": [
            {"fold": 1, "trial": 0, "value": 0.30, "n_estimators": 200, "max_depth": 4, "learning_rate": 0.05, "subsample": 0.9, "colsample_bytree": 0.9, "min_child_weight": 2},
            {"fold": 1, "trial": 1, "value": 0.34, "n_estimators": 300, "max_depth": 5, "learning_rate": 0.03, "subsample": 0.8, "colsample_bytree": 0.7, "min_child_weight": 3},
            {"fold": 2, "trial": 0, "value": 0.31, "n_estimators": 250, "max_depth": 3, "learning_rate": 0.06, "subsample": 0.9, "colsample_bytree": 0.9, "min_child_weight": 1},
            {"fold": 2, "trial": 1, "value": 0.33, "n_estimators": 350, "max_depth": 6, "learning_rate": 0.04, "subsample": 0.7, "colsample_bytree": 0.8, "min_child_weight": 4},
            {"fold": 3, "trial": 0, "value": 0.29, "n_estimators": 200, "max_depth": 4, "learning_rate": 0.05, "subsample": 0.9, "colsample_bytree": 0.6, "min_child_weight": 2},
            {"fold": 3, "trial": 1, "value": 0.36, "n_estimators": 280, "max_depth": 5, "learning_rate": 0.02, "subsample": 0.85, "colsample_bytree": 0.8, "min_child_weight": 3},
        ]
    }
}


def test_optuna_figuras():
    for fig in (charts.optuna_history(OPTUNA_RESULT), charts.optuna_importance(OPTUNA_RESULT)):
        exp = charts.save_all(fig)
        assert exp["png"][:4] == b"\x89PNG"
        assert exp["pdf"][:4] == b"%PDF"
