# M03 · Ingesta de archivos: previsualización, mapeo, normalización y calidad.
from __future__ import annotations

import json
import re

import pandas as pd
import streamlit as st

from core import state, ui
from views import fail, page

MIME = {
    "csv": "text/csv",
    "txt": "text/plain",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "json": "application/json",
    "geojson": "application/geo+json",
}


def _guess(columns: list[str], candidates: list[str]) -> int:
    for i, column in enumerate(columns):
        normalized = re.sub(r"[^a-z]", "", column.lower())
        if any(c in normalized for c in candidates):
            return i
    return 0


@page("M03", "Ingesta", "data:import")
def render() -> None:
    api = state.client()
    ui.page_header(
        "M03 · Conectores",
        "Carga de archivos y control de calidad",
        "CSV, Excel, JSON o GeoJSON. El sistema normaliza unidades y fechas, valida contra el catálogo y "
        "registra cada lote con su checksum, sus hallazgos y la versión del dataset.",
    )

    try:
        sources = api.get("/api/sources", {"limit": 200})["items"]
    except Exception as exc:  # noqa: BLE001
        fail(exc)
        return
    if not sources:
        ui.empty("No hay fuentes en el catálogo: registre una antes de cargar datos.")
        return

    c1, c2 = st.columns([1.4, 2])
    source = c1.selectbox("Fuente", [s["code"] for s in sources], format_func=lambda c: next(f"{c} · {s['name']}" for s in sources if s["code"] == c), key="ing_source")
    notes = c2.text_input("Notas del lote (opcional)", key="ing_notes")

    uploaded = st.file_uploader("Archivo", type=["csv", "xlsx", "json", "geojson"], key="ing_file")
    if uploaded is None:
        st.caption("Formatos: CSV/TXT, XLSX, JSON (lista de registros) y GeoJSON (FeatureCollection). Máximo 10 MB y 50 000 filas.")
        _history(api)
        return

    content = uploaded.getvalue()
    ext = uploaded.name.rsplit(".", 1)[-1].lower()
    mime = MIME.get(ext, "application/octet-stream")

    stored = st.session_state.get("ing_preview")
    if not stored or stored.get("name") != uploaded.name or stored.get("size") != len(content):
        try:
            with st.spinner("Leyendo el archivo…"):
                fetched = api.post_multipart(
                    "/api/ingest/preview",
                    {"file": (uploaded.name, content, mime)},
                    {},
                    timeout=120,
                )
        except Exception as exc:  # noqa: BLE001
            fail(exc)
            return
        stored = {"name": uploaded.name, "size": len(content), "data": fetched}
        st.session_state["ing_preview"] = stored
    data = stored["data"]
    columns = data["columns"]

    ui.kpis(
        [
            {"label": "Filas en el archivo", "value": ui.fmt_int(data["rows"]), "hint": f"formato {data['format']}"},
            {"label": "Columnas", "value": ui.fmt_int(len(columns)), "hint": "se mapean a continuación"},
            {"label": "Fuente", "value": source, "hint": "define el dataset de destino"},
            {"label": "Checksum", "value": data["checksum"][:10], "hint": "bloquea cargas idénticas"},
        ]
    )

    with st.expander("Ver primeras filas", expanded=True):
        st.dataframe(pd.DataFrame(data["sample"]), use_container_width=True, hide_index=True)

    st.divider()
    ui.section("Mapeo de columnas", "Indique qué columna contiene cada dato. La unidad es opcional: si falta, se asume la canónica.")
    m1, m2, m3 = st.columns(3)
    station_col = m1.selectbox("Estación", columns, index=_guess(columns, ["estacion", "station", "codigo"]), key="ing_station")
    date_col = m2.selectbox("Fecha (y hora)", columns, index=_guess(columns, ["fecha", "date", "periodo"]), key="ing_date")
    value_col = m3.selectbox("Valor", columns, index=_guess(columns, ["valor", "value", "medicion"]), key="ing_value")

    m4, m5, m6 = st.columns(3)
    unit_col = m4.selectbox("Unidad (opcional)", ["—"] + columns, index=0, key="ing_unit")
    mode = m5.radio("Variable", ["Columna del archivo", "Variable fija"], horizontal=True, key="ing_mode")
    if mode == "Columna del archivo":
        variable_col = m6.selectbox("Columna de variable", columns, index=_guess(columns, ["variable", "parametro", "param"]), key="ing_variable")
        fixed_variable = None
    else:
        variable_col = None
        try:
            variables = api.get("/api/variables")
        except Exception as exc:  # noqa: BLE001
            fail(exc)
            return
        fixed_variable = m6.selectbox("Variable canónica", [v["code"] for v in variables], format_func=lambda c: next(f"{c} · {v['name']}" for v in variables if v["code"] == c), key="ing_fixed")

    if variable_col is None and not fixed_variable:
        st.warning("Seleccione la columna de variable o una variable fija.")
        return

    mapping = {"station": station_col, "date": date_col, "value": value_col, "unit": None if unit_col == "—" else unit_col, "variable": variable_col, "fixed_variable": fixed_variable}

    col_a, col_b = st.columns([1, 3])
    if col_a.button("Validar y cargar", type="primary", use_container_width=True):
        try:
            with st.spinner("Validando y cargando…"):
                batch = api.post_multipart(
                    "/api/ingest/batches",
                    {"file": (uploaded.name, content, mime)},
                    {"source": source, "mapping": json.dumps(mapping), "notes": notes or None},
                    timeout=240,
                )
        except Exception as exc:  # noqa: BLE001
            fail(exc)
        else:
            st.session_state["ing_result"] = batch
            st.success(f"Lote procesado: {batch['rows_loaded']} filas cargadas de {batch['rows_received']}.")
    col_b.caption("Si el archivo ya fue cargado (mismo checksum), el sistema responde 409 y no duplica la versión.")

    result = st.session_state.get("ing_result")
    if result:
        _result(result)

    st.divider()
    _history(api)


def _result(batch: dict) -> None:
    loaded, rejected = batch["rows_loaded"], batch["rows_rejected"]
    ui.kpis(
        [
            {"label": "Cargadas", "value": ui.fmt_int(loaded), "hint": f"lote {batch['id'][:8]}", "tone": "ok" if loaded else "norm"},
            {"label": "Rechazadas", "value": ui.fmt_int(rejected), "hint": "ver hallazgos", "tone": "norm" if rejected else "ok"},
            {"label": "Versión del dataset", "value": f"v{batch.get('version_number') or '—'}", "hint": f"{batch['file_format'].upper()} · {batch['file_name'][:28]}"},
            {"label": "Estado", "value": "completado" if batch["status"] == "completed" else "fallido", "hint": batch.get("error") or "sin errores", "tone": "ok" if batch["status"] == "completed" else "norm"},
        ]
    )
    findings = batch.get("findings") or []
    if findings:
        rows = [
            {
                "fila": f["row"],
                "regla": f["rule"],
                "severidad": "rechazo" if f["severity"] == "rejected" else "advertencia",
                "mensaje": f["message"],
            }
            for f in findings[:200]
        ]
        ui.table(
            rows,
            [
                {"key": "fila", "label": "Fila", "kind": "integer"},
                {"key": "regla", "label": "Regla", "kind": "text"},
                {"key": "severidad", "label": "Severidad", "kind": "text"},
                {"key": "mensaje", "label": "Mensaje", "kind": "text"},
            ],
            number=1,
            title=f"Hallazgos de la carga ({len(findings)})",
            source="M03 · las advertencias se cargan con calidad «suspect»; los rechazos no se insertan.",
            interpretation_data={
                "resumen": f"{len(findings)} hallazgos sobre {batch['rows_received']} filas; {rejected} quedaron fuera y {loaded} se cargaron.",
                "hallazgos": [f"Regla más frecuente: {_top_rule(findings)}."] if findings else [],
                "significado": "Cada rechazo explica por qué una fila no entró; sin este registro la carga no sería auditable.",
                "limitaciones": ["El detalle se limita a 200 filas en pantalla; el lote conserva hasta 500 en la base."],
            },
            key="ing-findings",
        )
    else:
        ui.note("Sin hallazgos: todas las filas pasaron las reglas de calidad.")


def _top_rule(findings: list[dict]) -> str:
    counts: dict[str, int] = {}
    for f in findings:
        counts[f["rule"]] = counts.get(f["rule"], 0) + 1
    return max(counts, key=counts.get)


def _history(api) -> None:
    try:
        data = api.get("/api/ingest/batches", {"limit": 20})
    except Exception as exc:  # noqa: BLE001
        fail(exc)
        return
    ui.section("Historial de cargas", f"{data['total']} lotes registrados.")
    if not data["items"]:
        ui.empty("Aún no hay cargas registradas.")
        return
    rows = [
        {
            "fecha": (b["created_at"] or "")[:19].replace("T", " "),
            "fuente": b.get("source") or "—",
            "archivo": b["file_name"],
            "filas": b["rows_received"],
            "cargadas": b["rows_loaded"],
            "rechazadas": b["rows_rejected"],
            "estado": "completado" if b["status"] == "completed" else "fallido",
            "usuario": b.get("created_by") or "—",
            "checksum": b["checksum"][:10],
        }
        for b in data["items"]
    ]
    ui.table(
        rows,
        [
            {"key": "fecha", "label": "Fecha (UTC)", "kind": "text"},
            {"key": "fuente", "label": "Fuente", "kind": "text"},
            {"key": "archivo", "label": "Archivo", "kind": "text"},
            {"key": "filas", "label": "Filas", "kind": "integer"},
            {"key": "cargadas", "label": "Cargadas", "kind": "integer"},
            {"key": "rechazadas", "label": "Rechazadas", "kind": "integer"},
            {"key": "estado", "label": "Estado", "kind": "text"},
            {"key": "usuario", "label": "Usuario", "kind": "text"},
        ],
        number=2,
        title="Lotes de carga",
        source="M03 · cada lote conserva archivo, checksum, mapeo y hallazgos.",
        interpretation_data={
            "resumen": f"{data['total']} lotes; el checksum permite comprobar que un archivo no se cargó dos veces.",
            "hallazgos": [f"{sum(1 for b in data['items'] if b['status'] != 'completed')} lotes con estado distinto de «completed»."],
            "significado": "El historial es la trazabilidad de la ingesta: quién cargó qué, cuándo y con qué resultado.",
            "limitaciones": ["Se muestran los 20 lotes más recientes."],
        },
        key="ing-history",
    )
