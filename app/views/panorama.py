# M10 · Panorama: indicadores de infraestructura, excedencias, mapa y serie temporal.
from __future__ import annotations

from datetime import date, timedelta

import streamlit as st

from core import state, ui
from views import fail, page


def _short(iso: str | None) -> str:
    return f"{iso[0:4]}-{iso[5:7]}" if iso else "—"


def _filters(sources: list[dict], basins: list[str]) -> tuple[dict, list[tuple[str, str]]]:
    c1, c2, c3, c4 = st.columns([1.05, 1.4, 1.2, 1.35])
    origin = c1.selectbox(
        "Origen", ["all", "synthetic", "real"], format_func=lambda v: {"all": "Todos", "synthetic": "Sintéticos", "real": "Reales"}[v], key="p_origin"
    )
    source = c2.selectbox("Fuente", ["—"] + [s["code"] for s in sources], key="p_source")
    basin = c3.selectbox("Cuenca", ["—"] + basins, key="p_basin")
    date_from, date_to = ui.period_filter(c4, st, use_key="p_use_period", range_key="p_range")
    active: list[tuple[str, str]] = []
    if origin != "all":
        active.append(("Origen", {"synthetic": "Sintéticos", "real": "Reales"}[origin]))
    if source != "—":
        active.append(("Fuente", source))
    if basin != "—":
        active.append(("Cuenca", basin))
    if date_from:
        active.append(("Periodo", f"{date_from:%d/%m/%Y} – {(date_to - timedelta(days=1)):%d/%m/%Y}"))
    return {
        "origin": origin,
        "source": None if source == "—" else source,
        "basin": None if basin == "—" else basin,
        "from": date_from.isoformat() if date_from else None,
        "to": date_to.isoformat() if date_to else None,
    }, active


@page("M10", "Panorama", any_of=("dashboard:scientific", "dashboard:operational", "dashboard:executive"))
def render() -> None:
    api = state.client()
    try:
        sources = api.get("/api/sources", {"limit": 200})["items"]
        variables = api.get("/api/variables")
        stations = api.get("/api/stations")
        base = api.get("/api/dashboard/summary")
    except Exception as exc:  # noqa: BLE001
        fail(exc)
        return

    k = base["kpis"]
    synthetic = (k.get("synthetic_share") or 0) > 0
    ui.page_header(
        "M10 · Dashboard",
        "Panorama de la infraestructura",
        "Estado de la integración, excedencias frente al ECA de agua y serie mensual de un parámetro. "
        "Cada figura y tabla lleva su interpretación y se puede descargar.",
        synthetic=synthetic,
    )

    basins = sorted({s["basin"] for s in stations if s.get("basin")})
    filters, active = _filters(sources, basins)

    var_candidates = variables or []
    if not var_candidates:
        ui.empty("No hay variables cargadas. Ejecute la semilla del backend.")
        return
    default = next((v for v in var_candidates if v["code"] == "DBO5"), var_candidates[0])
    vc1, vc2 = st.columns([1.2, 2.2])
    var_code = vc1.selectbox(
        "Variable del mapa y la serie",
        [v["code"] for v in var_candidates],
        index=[v["code"] for v in var_candidates].index(default["code"]),
        format_func=lambda c: next((f"{v['name']} ({v['canonical_unit']})" for v in var_candidates if v["code"] == c), c),
        key="p_var",
    )
    station_options = ["—"] + [s["code"] for s in stations]
    station = vc2.selectbox("Estación (opcional, solo para la serie)", station_options, key="p_station")
    chips = list(active)
    chips.append(("Variable", var_code))
    if station != "—":
        chips.append(("Estación", station))
    ui.filter_chips(
        chips,
        clear_keys=("p_origin", "p_source", "p_basin", "p_use_period", "p_range", "p_var", "p_station"),
    )

    try:
        summary = api.get("/api/dashboard/summary", filters)
        exceed = api.get("/api/dashboard/exceedances", filters)
        payload_map = api.get("/api/dashboard/map", {**filters, "variable": var_code})
        payload_ts = api.get("/api/dashboard/timeseries", {**filters, "variable": var_code, "station": None if station == "—" else station})
    except Exception as exc:  # noqa: BLE001
        fail(exc)
        return

    sk = summary["kpis"]
    rate = sk.get("exceedance_rate")
    ci = sk.get("exceedance_ci")
    ui.kpis(
        [
            {"label": "Observaciones", "value": ui.fmt_int(sk["observations"]), "hint": f"{_short(sk.get('period_start'))} → {_short(sk.get('period_end'))}"},
            {"label": "Estaciones con datos", "value": f"{sk['stations']} / {sk['stations_total']}", "hint": "activas en el catálogo"},
            {"label": "Fuentes verificadas", "value": f"{sk['sources_verified']} / {sk['sources']}", "hint": "acceso comprobado"},
            {"label": "Completitud de metadatos", "value": ui.fmt_pct(sk.get("metadata_completeness"), 0), "hint": "meta ≥ 90 %", "tone": "ochre"},
            {
                "label": "Excedencias ECA",
                "value": ui.fmt_pct(rate, 1) if rate is not None else "—",
                "hint": f"IC 95 %: {ci[0] * 100:.1f} – {ci[1] * 100:.1f} %" if ci else "sin umbrales aplicables",
                "tone": "norm" if (rate or 0) > 0 else "ok",
            },
            {"label": "Cobertura de linaje", "value": ui.fmt_pct(sk.get("lineage_coverage"), 0), "hint": "observaciones con versión de dataset", "tone": "ok"},
        ]
    )

    if synthetic:
        ui.synthetic_banner(sk.get("synthetic_share"))

    ui.figure(
        "station_map",
        {**payload_map, "_station": None},
        number=1,
        title=f"Estaciones y excedencias de {payload_map['variable']['name']}",
        source=f"Fuente: PRJ-15 · {len(payload_map['stations'])} estaciones · filtros: origen {filters['origin']}, "
        f"fuente {filters['source'] or 'todas'}, cuenca {filters['basin'] or 'todas'}.",
        data=payload_map.get("interpretation"),
        key="panorama-map",
    )
    ui.figure(
        "exceedances",
        exceed,
        number=2,
        title="Proporción de excedencias por parámetro",
        source="Fuente: PRJ-15 · observaciones con umbral ECA vigente · barras de error: IC 95 % (Wilson).",
        data=exceed.get("interpretation"),
        key="panorama-exc",
    )

    ui.figure(
        "timeseries",
        {**payload_ts, "_station": None if station == "—" else station},
        number=3,
        title=f"Serie mensual de {payload_ts['variable']['name']}"
        + ("" if station == "—" else f" · estación {station}"),
        source=f"Fuente: PRJ-15 · agregación mensual en America/Lima · n = {sum(p['n'] for p in payload_ts['points']):,} registros.",
        data=payload_ts.get("interpretation"),
        key="panorama-ts",
    )

    # Tabla de cobertura: complementa las figuras sin repetir el mismo dato.
    rows = [
        {
            "code": s["code"],
            "name": s["name"],
            "verify": s["verification_status"],
            "license": s["license"] or "sin declarar",
            "completeness": s["metadata_completeness"],
            "stations": s["station_count"],
        }
        for s in sources
    ]
    completeness = [s["metadata_completeness"] for s in sources]
    verified = sum(1 for s in sources if s["verification_status"] == "verificada")
    ui.table(
        rows,
        [
            {"key": "code", "label": "Código", "kind": "text"},
            {"key": "name", "label": "Fuente", "kind": "text"},
            {"key": "verify", "label": "Verificación", "kind": "text"},
            {"key": "completeness", "label": "Completitud", "unit": "%", "kind": "percent", "decimals": 1},
            {"key": "stations", "label": "Estaciones", "kind": "integer"},
        ],
        export_columns=[
            {"key": "code", "label": "Código", "kind": "text"},
            {"key": "name", "label": "Fuente", "kind": "text"},
            {"key": "verify", "label": "Verificación", "kind": "text"},
            {"key": "license", "label": "Licencia", "kind": "text"},
            {"key": "completeness", "label": "Completitud", "unit": "%", "kind": "percent", "decimals": 1},
            {"key": "stations", "label": "Estaciones", "kind": "integer"},
        ],
        number=1,
        title="Cobertura del catálogo de fuentes",
        source=f"Fuente: catálogo M02 · {len(sources)} fuentes · completitud calculada sobre campos obligatorios.",
        interpretation_data={
            "resumen": f"El catálogo reúne {len(sources)} fuentes; {verified} tienen acceso verificado y la completitud media de metadatos es {sum(completeness) / len(completeness) * 100:.0f} %.",
            "hallazgos": [
                f"{sum(1 for s in sources if s['verification_status'] == 'pendiente')} fuentes siguen pendientes de verificación de acceso.",
                "La licencia se declara en el catálogo y se propaga a las exportaciones.",
            ],
            "significado": "La cobertura de metadatos condiciona la comparabilidad: una fuente incompleta obliga a revisar su ficha antes de usarla en un análisis conjunto.",
            "limitaciones": [
                "La completitud mide campos llenos, no su exactitud.",
                "La verificación de acceso se documenta por fecha; puede cambiar sin aviso de la institución.",
            ],
        },
        key="panorama-coverage",
    )
    st.caption(
        "Filtros aplicados: origen "
        f"{filters['origin']}, fuente {filters['source'] or 'todas'}, cuenca {filters['basin'] or 'todas'}, "
        f"periodo {filters['from'] or 'inicio'} → {filters['to'] or 'hoy'}."
    )
