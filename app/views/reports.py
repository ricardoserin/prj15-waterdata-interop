# M11 · Informes operacional, gerencial y científico en PDF, DOCX y XLSX.
from __future__ import annotations

from datetime import date, timedelta

import streamlit as st

from core import state, ui
from views import fail, page

KINDS = {
    "operational": {
        "title": "Operacional",
        "desc": "Cargas, fuentes, calidad y excedencias del periodo. Para el equipo que opera los datos.",
        "sections": ["Indicadores de integración", "Catálogo y completitud", "Excedencias por parámetro", "Serie mensual"],
        "icon": "🛠",
    },
    "management": {
        "title": "Gerencial",
        "desc": "Indicadores agregados, tendencia de excedencias y estado de las fuentes. Para decisiones de gestión.",
        "sections": ["KPIs con IC", "Excedencias por parámetro", "Mapa de estaciones", "Cobertura de fuentes"],
        "icon": "📊",
    },
    "audit": {
        "title": "Auditoría",
        "desc": "Eventos de bitácora del periodo, accesos denegados y verificación de la cadena de hash.",
        "sections": ["Indicadores de la bitácora", "Cadena de integridad", "Eventos del periodo"],
        "icon": "🔐",
    },
    "scientific": {
        "title": "Científico",
        "desc": "EDA, comparación de los modelos, pruebas estadísticas y SHAP. Para el informe de investigación.",
        "sections": ["Resumen descriptivo", "Modelos y métricas", "Pruebas estadísticas", "SHAP", "Confusión y ROC"],
        "icon": "🔬",
    },
}
FORMATS = {"pdf": ("PDF", "application/pdf"), "docx": ("Word", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"), "xlsx": ("Excel", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}


@page("M11", "Reportes", "reports:generate")
def render() -> None:
    api = state.client()
    ui.page_header(
        "M11 · Informes",
        "Reportes operacionales, de gestión y científicos",
        "El mismo contenido en PDF, Word y Excel: indicadores, tablas y figuras con su interpretación al pie. "
        "Cada descarga queda registrada en la bitácora.",
    )

    kind = st.radio(
        "Tipo de informe",
        list(KINDS),
        format_func=lambda k: f"{KINDS[k]['icon']}  {KINDS[k]['title']}",
        horizontal=True,
        key="rep_kind",
    )
    st.markdown(f"<p style='color:#4a5a63;font-size:.9rem;margin:.2rem 0 .6rem 0;'>{KINDS[kind]['desc']}</p>", unsafe_allow_html=True)

    try:
        sources = api.get("/api/sources", {"limit": 200})["items"]
        stations = api.get("/api/stations")
    except Exception as exc:  # noqa: BLE001
        fail(exc)
        return

    c1, c2, c3, c4 = st.columns([1.05, 1.4, 1.2, 1.35])
    origin = c1.selectbox("Origen", ["all", "synthetic", "real"], format_func=lambda v: {"all": "Todos", "synthetic": "Sintéticos", "real": "Reales"}[v], key="rep_origin")
    source = c2.selectbox("Fuente", ["—"] + [s["code"] for s in sources], key="rep_source")
    basins = sorted({s["basin"] for s in stations if s.get("basin")})
    basin = c3.selectbox("Cuenca", ["—"] + basins, key="rep_basin")
    date_from, date_to = ui.period_filter(c4, st, use_key="rep_use_period", range_key="rep_range", label="Periodo")
    active: list[tuple[str, str]] = []
    if origin != "all":
        active.append(("Origen", {"synthetic": "Sintéticos", "real": "Reales"}[origin]))
    if source != "—":
        active.append(("Fuente", source))
    if basin != "—":
        active.append(("Cuenca", basin))
    if date_from:
        active.append(("Periodo", f"{date_from:%d/%m/%Y} – {(date_to - timedelta(days=1)):%d/%m/%Y}"))
    ui.filter_chips(active, clear_keys=("rep_origin", "rep_source", "rep_basin", "rep_use_period", "rep_range"))

    experiment_id = None
    if kind == "scientific":
        try:
            experiments = api.get("/api/ml/experiments", {"limit": 20})["items"]
        except Exception:  # noqa: BLE001
            experiments = []
        completed = [e for e in experiments if e["status"] == "completed"]
        if completed:
            choice = st.selectbox(
                "Experimento de IA",
                ["Último disponible"] + [f"{e['created_at'][:19]} · {e['name']} · {e.get('best_model')}" for e in completed],
                key="rep_exp",
            )
            if choice != "Último disponible":
                experiment_id = completed[[f"{e['created_at'][:19]} · {e['name']} · {e.get('best_model')}" for e in completed].index(choice)]["id"]
        else:
            st.caption("Sin experimentos registrados: el informe científico se generará solo con el EDA.")

    formats = st.multiselect("Formatos", list(FORMATS), default=["pdf", "docx", "xlsx"], format_func=lambda f: FORMATS[f][0], key="rep_formats")
    narrate = ui.llm_configured() and st.checkbox("Añadir resumen narrativo con IA", key="rep_llm", help="El modelo redacta un párrafo a partir de los indicadores; las cifras siguen siendo del backend.")
    params = {
        "origin": origin,
        "source": None if source == "—" else source,
        "basin": None if basin == "—" else basin,
        "from": date_from.isoformat() if date_from else None,
        "to": date_to.isoformat() if date_to else None,
        "experiment_id": experiment_id,
        "narrate": narrate,
        "provider": ui.llm_provider() if narrate else None,
    }

    with st.expander("Contenido del informe", expanded=False):
        for item in KINDS[kind]["sections"]:
            st.markdown(f"- {item}")
        st.caption("Cada tabla y figura lleva resumen, hallazgos, significado y limitaciones. El aviso de datos sintéticos aparece en la portada y en cada hoja.")

    if st.button("Generar informe", type="primary", disabled=not formats):
        generated = {}
        with st.spinner("Generando el informe…"):
            for fmt in formats:
                try:
                    data, _ = api.get_bytes(f"/api/reports/{kind}.{fmt}", params, timeout=180)
                except Exception as exc:  # noqa: BLE001
                    fail(exc)
                    break
                generated[fmt] = data
        if generated:
            st.session_state["rep_files"] = {"kind": kind, "files": generated, "params": params}

    stored = st.session_state.get("rep_files")
    if stored:
        st.success(f"Informe {KINDS[stored['kind']]['title'].lower()} generado: {len(stored['files'])} formato(s). Quedó registrado en la bitácora.")
        cols = st.columns(len(stored["files"]))
        for col, (fmt, data) in zip(cols, stored["files"].items()):
            label, mime = FORMATS[fmt]
            size_kb = len(data) / 1024
            col.download_button(
                f"Descargar {label} · {size_kb:,.0f} KB",
                data,
                f"PRJ15_{stored['kind']}_{date.today():%Y%m%d}.{fmt}",
                mime,
                key=f"rep-{fmt}",
                use_container_width=True,
            )
        sp = stored["params"]
        st.caption(
            "Filtros aplicados: origen "
            f"{sp['origin']}, fuente {sp['source'] or 'todas'}, cuenca {sp['basin'] or 'todas'}, "
            f"periodo {sp['from'] or 'inicio'} → {sp['to'] or 'hoy'}."
        )
