# M04 · Observaciones normalizadas: consulta filtrada, paginación y exportación.
from __future__ import annotations

import math
from datetime import date, timedelta

import streamlit as st

from core import state, ui
from views import fail, page

FLAGS = {"ok": "Válido", "suspect": "Sospechoso", "invalid": "Inválido", "unchecked": "Sin verificar", "duplicate": "Duplicado", "missing": "Faltante"}
PAGE_SIZE = 100


@page("M04", "Observaciones", "data:read")
def render() -> None:
    api = state.client()
    ui.page_header(
        "M04 · Datos normalizados",
        "Observaciones",
        "Valor normalizado y valor original conviven en cada fila. La marca de origen indica si el registro es "
        "sintético y la versión del dataset permite reconstruir la transformación.",
    )
    try:
        sources = api.get("/api/sources", {"limit": 200})["items"]
        variables = api.get("/api/variables")
        stations = api.get("/api/stations")
    except Exception as exc:  # noqa: BLE001
        fail(exc)
        return

    c1, c2, c3, c4 = st.columns([1.2, 1.5, 1.4, 1.0])
    source = c1.selectbox("Fuente", ["—"] + [s["code"] for s in sources], key="o_source")
    station = c2.selectbox("Estación", ["—"] + [s["code"] for s in stations], key="o_station")
    variable = c3.selectbox(
        "Variable", ["—"] + [v["code"] for v in variables], format_func=lambda c: c if c == "—" else next(f"{v['name']} ({v['canonical_unit']})" for v in variables if v["code"] == c), key="o_var"
    )
    origin = c4.selectbox("Origen", ["all", "synthetic", "real"], format_func=lambda v: {"all": "Todos", "synthetic": "Sintéticos", "real": "Reales"}[v], key="o_origin")

    c5, c6 = st.columns([1.2, 1.2])
    quality = c5.selectbox("Calidad", ["—"] + list(FLAGS), format_func=lambda v: "Todas" if v == "—" else FLAGS[v], key="o_quality")
    date_from, date_to = ui.period_filter(c6, st, use_key="o_use_period", range_key="o_range", label="Periodo")
    active: list[tuple[str, str]] = []
    if source != "—":
        active.append(("Fuente", source))
    if station != "—":
        active.append(("Estación", station))
    if variable != "—":
        active.append(("Variable", variable))
    if quality != "—":
        active.append(("Calidad", FLAGS.get(quality, quality)))
    if origin != "all":
        active.append(("Origen", {"synthetic": "Sintéticos", "real": "Reales"}[origin]))
    if date_from:
        active.append(("Periodo", f"{date_from:%d/%m/%Y} – {(date_to - timedelta(days=1)):%d/%m/%Y}"))
    ui.filter_chips(
        active,
        clear_keys=("o_source", "o_station", "o_var", "o_origin", "o_quality", "o_use_period", "o_range", "o_page"),
        page_key="o_page",
    )
    signature = (source, station, variable, quality, origin, date_from, date_to)
    if st.session_state.get("_o_sig") != signature:
        st.session_state["_o_sig"] = signature
        st.session_state["o_page"] = 1
    page_no = max(1, int(st.session_state.get("o_page", 1)))

    params = {
        "source": None if source == "—" else source,
        "station": None if station == "—" else station,
        "variable": None if variable == "—" else variable,
        "quality": None if quality == "—" else quality,
        "origin": origin,
        "from": date_from.isoformat() if date_from else None,
        "to": date_to.isoformat() if date_to else None,
        "limit": PAGE_SIZE,
        "offset": (page_no - 1) * PAGE_SIZE,
    }
    try:
        data = api.get("/api/observations", params)
    except Exception as exc:  # noqa: BLE001
        fail(exc)
        return

    total = data["total"]
    pages = max(1, math.ceil(total / PAGE_SIZE))
    if page_no > pages:
        page_no = pages
        st.session_state["o_page"] = pages
        params["offset"] = (page_no - 1) * PAGE_SIZE
        data = api.get("/api/observations", params)

    items = data["items"]
    nulls = sum(1 for r in items if r["value"] is None)
    exceed = sum(1 for r in items if r["exceeds_eca"])
    synth = sum(1 for r in items if r["is_synthetic"])
    span = f"{items[-1]['observed_at'][:10]} → {items[0]['observed_at'][:10]}" if items else "—"

    ui.kpis(
        [
            {"label": "Registros filtrados", "value": ui.fmt_int(total), "hint": f"página {page_no} de {pages}"},
            {"label": "En esta página", "value": ui.fmt_int(len(items)), "hint": span},
            {"label": "Valores nulos", "value": ui.fmt_int(nulls), "hint": "se conservan y se marcan", "tone": "ochre" if nulls else "ok"},
            {"label": "Excedencias ECA", "value": ui.fmt_int(exceed), "hint": "en la página visible", "tone": "norm" if exceed else "ok"},
            {"label": "Sintéticos", "value": ui.fmt_int(synth), "hint": "de los registros de la página", "tone": "ochre" if synth else "ok"},
        ]
    )

    rows = [
        {
            "observed_at": r["observed_at"],
            "station": r["station_code"],
            "variable": r["variable_code"],
            "value": r["value"],
            "unit": r["unit"],
            "raw": f"{r['raw_value']} {r['raw_unit']}" if r["raw_value"] is not None else "—",
            "quality": FLAGS.get(r["quality_flag"], r["quality_flag"]),
            "exceeds": "sí" if r["exceeds_eca"] else ("no" if r["exceeds_eca"] is False else "—"),
            "dataset": f"{r['dataset_code']} v{r['dataset_version']}",
            "synthetic": "sí" if r["is_synthetic"] else "no",
        }
        for r in items
    ]
    ui.table(
        rows,
        [
            {"key": "observed_at", "label": "Fecha (UTC)", "kind": "datetime"},
            {"key": "station", "label": "Estación", "kind": "text"},
            {"key": "variable", "label": "Variable", "kind": "text"},
            {"key": "value", "label": "Valor", "kind": "number", "decimals": 3},
            {"key": "unit", "label": "Unidad", "kind": "text"},
            {"key": "quality", "label": "Calidad", "kind": "text"},
            {"key": "exceeds", "label": "Excede ECA", "kind": "text"},
            {"key": "synthetic", "label": "Sintético", "kind": "text"},
        ],
        export_columns=[
            {"key": "observed_at", "label": "Fecha y hora (UTC)", "kind": "datetime"},
            {"key": "station", "label": "Estación", "kind": "text"},
            {"key": "variable", "label": "Variable", "kind": "text"},
            {"key": "value", "label": "Valor normalizado", "kind": "number", "decimals": 3},
            {"key": "unit", "label": "Unidad", "kind": "text"},
            {"key": "raw", "label": "Valor original", "kind": "text"},
            {"key": "quality", "label": "Calidad", "kind": "text"},
            {"key": "exceeds", "label": "Excede ECA", "kind": "text"},
            {"key": "dataset", "label": "Dataset", "kind": "text"},
            {"key": "synthetic", "label": "Sintético", "kind": "text"},
        ],
        number=1,
        title=f"Observaciones normalizadas · página {page_no} de {pages}",
        source=f"Fuente: M04 · {len(items)} filas visibles de {total:,} · orden: fecha descendente.",
        interpretation_data={
            "resumen": f"La consulta devuelve {total:,} registros; esta página muestra {len(items)} y abarca {span}.",
            "hallazgos": [
                f"{nulls} valores nulos y {exceed} excedencias del ECA en la página.",
                f"{synth} registros son sintéticos y quedan marcados en la columna correspondiente.",
            ],
            "significado": "El valor normalizado permite comparar entre fuentes; el valor original se conserva para auditar la conversión de unidades.",
            "limitaciones": [
                "La página muestra un subconjunto: los conteos de excedencias no representan el total filtrado.",
                "Las fechas se presentan en UTC; la zona America/Lima se aplica en las agregaciones del panorama.",
            ],
        },
        key=f"obs-{page_no}-{total}",
    )

    nav1, nav2, nav3, nav4 = st.columns([1, 1, 3, 1.4])
    if nav1.button("← Anterior", disabled=page_no <= 1, use_container_width=True):
        st.session_state["o_page"] = page_no - 1
        st.rerun()
    if nav2.button("Siguiente →", disabled=page_no >= pages, use_container_width=True):
        st.session_state["o_page"] = page_no + 1
        st.rerun()
    nav3.caption(f"Página {page_no} de {pages} · {PAGE_SIZE} filas por página")
    nav4.caption("Descarga: hoja de datos + interpretación")
