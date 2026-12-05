# M07 · Análisis exploratorio: descriptivos, faltantes, distribución, atípicos y correlaciones.
from __future__ import annotations

from datetime import date, timedelta

import streamlit as st

from core import state, ui
from views import fail, page


def _filters(sources: list[dict], basins: list[str]) -> dict:
    c1, c2, c3, c4 = st.columns([1.05, 1.4, 1.2, 1.35])
    origin = c1.selectbox("Origen", ["all", "synthetic", "real"], format_func=lambda v: {"all": "Todos", "synthetic": "Sintéticos", "real": "Reales"}[v], key="e_origin")
    source = c2.selectbox("Fuente", ["—"] + [s["code"] for s in sources], key="e_source")
    basin = c3.selectbox("Cuenca", ["—"] + basins, key="e_basin")
    date_from, date_to = ui.period_filter(c4, st, use_key="e_period", range_key="e_range", label="Periodo (desde / hasta)")
    active: list[tuple[str, str]] = []
    if origin != "all":
        active.append(("Origen", {"synthetic": "Sintéticos", "real": "Reales"}[origin]))
    if source != "—":
        active.append(("Fuente", source))
    if basin != "—":
        active.append(("Cuenca", basin))
    if date_from:
        active.append(("Periodo", f"{date_from:%d/%m/%Y} – {(date_to - timedelta(days=1)):%d/%m/%Y}"))
    ui.filter_chips(active, clear_keys=("e_origin", "e_source", "e_basin", "e_period", "e_range"))
    return {
        "origin": origin,
        "source": None if source == "—" else source,
        "basin": None if basin == "—" else basin,
        "from": date_from.isoformat() if date_from else None,
        "to": date_to.isoformat() if date_to else None,
    }


@page("M07", "EDA", "eda:read")
def render() -> None:
    api = state.client()
    try:
        sources = api.get("/api/sources", {"limit": 200})["items"]
        stations = api.get("/api/stations")
    except Exception as exc:  # noqa: BLE001
        fail(exc)
        return

    ui.page_header(
        "M07 · Análisis exploratorio",
        "Exploración de los datos normalizados",
        "Descriptivos, faltantes, atípicos y correlaciones calculados con los mismos filtros del tablero. "
        "Cada figura y tabla se puede descargar y lleva su interpretación al pie.",
    )
    basins = sorted({s["basin"] for s in stations if s.get("basin")})
    filters = _filters(sources, basins)

    try:
        summary = api.get("/api/eda/summary", filters)
    except Exception as exc:  # noqa: BLE001
        fail(exc)
        return

    if not summary["variables"]:
        ui.empty("No hay observaciones para los filtros seleccionados.")
        return

    variables = summary["variables"]
    total_outliers = sum(v["outliers"] for v in variables)
    missing_pct = 100 * summary.get("missing_total", 0) / max(summary["n_observations"], 1)
    ui.kpis(
        [
            {"label": "Observaciones", "value": ui.fmt_int(summary["n_observations"]), "hint": f"{summary['n_stations']} estaciones"},
            {"label": "Variables", "value": ui.fmt_int(summary["n_variables"]), "hint": "con al menos un registro"},
            {"label": "Valores nulos", "value": ui.fmt_pct(missing_pct / 100, 1), "hint": "sobre el total filtrado", "tone": "ochre" if missing_pct else "ok"},
            {"label": "Atípicos (1.5 × IQR)", "value": ui.fmt_int(total_outliers), "hint": "se listan, no se eliminan", "tone": "ochre" if total_outliers else "ok"},
            {"label": "Duplicados", "value": ui.fmt_int(summary["duplicates"]), "hint": "misma estación, variable y fecha", "tone": "norm" if summary["duplicates"] else "ok"},
        ]
    )

    rows = [
        {
            "code": v["code"],
            "name": v["name"],
            "unit": v["unit"],
            "n": v["n"],
            "missing_pct": v["missing_pct"] / 100,
            "min": v["min"],
            "p25": v["p25"],
            "median": v["median"],
            "p75": v["p75"],
            "max": v["max"],
            "mean": v["mean"],
            "sd": v["sd"],
            "outliers": v["outliers"],
            "eca_min": v["eca_min"],
            "eca_max": v["eca_max"],
        }
        for v in variables
    ]
    ui.table(
        rows,
        [
            {"key": "code", "label": "Variable", "kind": "text"},
            {"key": "unit", "label": "Unidad", "kind": "text"},
            {"key": "n", "label": "Registros", "kind": "integer"},
            {"key": "missing_pct", "label": "Faltantes", "unit": "%", "kind": "percent", "decimals": 1},
            {"key": "median", "label": "Mediana", "kind": "number", "decimals": 2},
            {"key": "p25", "label": "P25", "kind": "number", "decimals": 2},
            {"key": "p75", "label": "P75", "kind": "number", "decimals": 2},
            {"key": "outliers", "label": "Atípicos", "kind": "integer"},
        ],
        export_columns=[
            {"key": "code", "label": "Variable", "kind": "text"},
            {"key": "name", "label": "Nombre", "kind": "text"},
            {"key": "unit", "label": "Unidad", "kind": "text"},
            {"key": "n", "label": "Registros", "kind": "integer"},
            {"key": "missing_pct", "label": "Faltantes", "unit": "%", "kind": "percent", "decimals": 1},
            {"key": "min", "label": "Mínimo", "kind": "number", "decimals": 3},
            {"key": "p25", "label": "P25", "kind": "number", "decimals": 3},
            {"key": "median", "label": "Mediana", "kind": "number", "decimals": 3},
            {"key": "p75", "label": "P75", "kind": "number", "decimals": 3},
            {"key": "max", "label": "Máximo", "kind": "number", "decimals": 3},
            {"key": "mean", "label": "Media", "kind": "number", "decimals": 3},
            {"key": "sd", "label": "Desviación", "kind": "number", "decimals": 3},
            {"key": "outliers", "label": "Atípicos", "kind": "integer"},
            {"key": "eca_min", "label": "ECA mínimo", "kind": "number", "decimals": 3},
            {"key": "eca_max", "label": "ECA máximo", "kind": "number", "decimals": 3},
        ],
        number=1,
        title="Resumen descriptivo por variable",
        source=f"Fuente: M07 · {summary['n_observations']:,} observaciones · atípicos por criterio 1.5 × IQR.",
        interpretation_data=summary.get("interpretation"),
        key="eda-summary",
    )

    st.divider()
    ui.section("Distribución", "Histograma, cuantiles y atípicos de la variable seleccionada.")
    codes = [v["code"] for v in variables]
    default = "DBO5" if "DBO5" in codes else codes[0]
    var_code = st.selectbox(
        "Variable",
        codes,
        index=codes.index(default),
        format_func=lambda c: next(f"{v['name']} ({v['unit']})" for v in variables if v["code"] == c),
        key="e_var",
    )
    try:
        dist = api.get("/api/eda/distribution", {**filters, "variable": var_code, "bins": 24})
    except Exception as exc:  # noqa: BLE001
        fail(exc)
        dist = None

    if dist:
        ui.figure(
            "histogram",
            dist,
            number=1,
            title=f"Distribución de {dist['variable']['name']}",
            source=f"Fuente: M07 · n = {dist['n']:,} valores · atípicos: {dist['outliers_total']} · ECA de referencia al frente.",
            data=dist.get("interpretation"),
            key=f"eda-hist-{var_code}",
        )

    ui.section("Correlaciones", "Spearman sobre pares completos. Elija entre 2 y 8 variables.")
    top = sorted(variables, key=lambda v: v["n"], reverse=True)[:5]
    chosen = st.multiselect(
        "Variables",
        codes,
        default=[v["code"] for v in top],
        max_selections=8,
        format_func=lambda c: c,
        key="e_corr_vars",
    )
    if len(chosen) >= 2:
        try:
            corr = api.get("/api/eda/correlation", {**filters, "variables": ",".join(chosen)})
        except Exception as exc:  # noqa: BLE001
            fail(exc)
            corr = None
        if corr:
            ui.figure(
                "correlation",
                corr,
                number=2,
                title="Correlación entre variables (Spearman)",
                source=f"Fuente: M07 · {len(corr['codes'])} variables · pares completos estación–fecha.",
                data=corr.get("interpretation"),
                key="eda-corr",
            )
            if corr.get("pairs"):
                ui.table(
                    corr["pairs"],
                    [
                        {"key": "a", "label": "Variable A", "kind": "text"},
                        {"key": "b", "label": "Variable B", "kind": "text"},
                        {"key": "rho", "label": "ρ", "kind": "number", "decimals": 3},
                        {"key": "n", "label": "Pares", "kind": "integer"},
                    ],
                    number=2,
                    title="Pares con mayor correlación absoluta",
                    source="Fuente: M07 · ordenado por |ρ| descendente · se muestran hasta 20 pares.",
                    interpretation_data={
                        "resumen": f"Se identificaron {len(corr['pairs'])} pares con datos suficientes; el primero alcanza ρ = {corr['pairs'][0]['rho']:.2f}.",
                        "hallazgos": [
                            f"{sum(1 for p in corr['pairs'] if abs(p['rho']) >= 0.7)} pares superan |ρ| ≥ 0,70.",
                            f"El par con menos pares cuenta con {min(p['n'] for p in corr['pairs'])} observaciones simultáneas.",
                        ],
                        "significado": "Los pares muy correlacionados son candidatos a redundancia; en un modelo aportan poca información nueva y pueden inflar la varianza.",
                        "limitaciones": [
                            "La correlación mide asociación monótona, no causalidad.",
                            "Un ρ alto puede deberse a una tendencia temporal común más que a una relación física.",
                        ],
                    },
                    key="eda-pairs",
                )
    else:
        st.caption("Seleccione al menos dos variables para calcular la matriz.")
