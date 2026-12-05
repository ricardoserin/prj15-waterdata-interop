# M15 · Alertas: generación por reglas, reconocimiento y cierre.
from __future__ import annotations

import streamlit as st

from core import state, ui
from views import fail, page

KIND = {"quality": "Calidad", "integration": "Integración", "exceedance": "Excedencia", "pipeline": "Pipeline"}
SEVERITY = {"info": "Informativa", "warning": "Advertencia", "critical": "Crítica"}
STATUS = {"open": "Abierta", "ack": "Reconocida", "closed": "Cerrada"}


@page("M15", "Alertas", "alerts:read")
def render() -> None:
    api = state.client()
    ui.page_header(
        "M15 · Alertas",
        "Alertas operativas",
        "Reglas sobre cargas, excedencias y fuentes: cada alerta conserva su huella, quién la reconoció y cuándo se cerró.",
    )
    try:
        summary = api.get("/api/alerts/summary")
    except Exception as exc:  # noqa: BLE001
        fail(exc)
        return

    open_counts = summary["open"]
    ui.kpis(
        [
            {"label": "Abiertas", "value": ui.fmt_int(sum(open_counts.values())), "hint": "requieren revisión", "tone": "norm" if sum(open_counts.values()) else "ok"},
            {"label": "Críticas abiertas", "value": ui.fmt_int(open_counts.get("critical", 0)), "hint": "prioridad alta", "tone": "norm" if open_counts.get("critical") else "ok"},
            {"label": "Advertencias abiertas", "value": ui.fmt_int(open_counts.get("warning", 0)), "hint": "seguimiento", "tone": "ochre" if open_counts.get("warning") else "ok"},
            {"label": "Reconocidas", "value": ui.fmt_int(sum(summary["ack"].values())), "hint": "en curso"},
        ]
    )

    c1, c2 = st.columns([1, 3])
    if state.can("alerts:manage"):
        if c1.button("Evaluar reglas", type="primary", use_container_width=True):
            try:
                with st.spinner("Evaluando reglas…"):
                    result = api.post("/api/alerts/evaluate")
            except Exception as exc:  # noqa: BLE001
                fail(exc)
            else:
                ui.flash(f"Evaluación completada: {result['created']} alertas nuevas.")
    c2.caption("Reglas: rechazo de filas por carga, lotes fallidos, excedencias sobre el umbral y fuentes sin verificar.")

    status_filter = st.selectbox("Estado", ["open", "ack", "closed", "all"], format_func=lambda s: "Todas" if s == "all" else STATUS[s], key="al_status")
    try:
        data = api.get("/api/alerts", {"status": status_filter, "limit": 100})
    except Exception as exc:  # noqa: BLE001
        fail(exc)
        return
    if not data["items"]:
        ui.empty("No hay alertas con ese filtro.")
        return

    rows = [
        {
            "fecha": (a["created_at"] or "")[:16].replace("T", " "),
            "severidad": SEVERITY.get(a["severity"], a["severity"]),
            "tipo": KIND.get(a["kind"], a["kind"]),
            "titulo": a["title"],
            "estado": STATUS.get(a["status"], a["status"]),
            "recurso": a.get("resource_type") or "—",
        }
        for a in data["items"]
    ]
    ui.table(
        rows,
        [
            {"key": "fecha", "label": "Fecha (UTC)", "kind": "text"},
            {"key": "severidad", "label": "Severidad", "kind": "text"},
            {"key": "tipo", "label": "Tipo", "kind": "text"},
            {"key": "titulo", "label": "Alerta", "kind": "text"},
            {"key": "estado", "label": "Estado", "kind": "text"},
            {"key": "recurso", "label": "Recurso", "kind": "text"},
        ],
        number=1,
        title=f"Alertas ({data['total']})",
        source="M15 · una alerta por huella y periodo; no se duplica mientras siga abierta o reconocida.",
        interpretation_data={
            "resumen": f"{data['total']} alertas con el filtro actual; {sum(open_counts.values())} permanecen abiertas en total.",
            "hallazgos": [f"Severidad dominante: {max(open_counts, key=open_counts.get) if open_counts else 'ninguna'}."],
            "significado": "La alerta convierte una medición en una acción: alguien debe reconocerla y cerrarla con una nota.",
            "limitaciones": ["Las reglas se evalúan a demanda; no hay demonio de fondo que las dispare cada hora."],
        },
        key="alerts-table",
    )

    if not state.can("alerts:manage"):
        return
    ui.section("Gestión", "Reconozca para indicar que está en curso; cierre con una nota cuando esté resuelta.")
    options = {f"{a['title']} · {a['status']}": a for a in data["items"]}
    choice = st.selectbox("Alerta", ["—"] + list(options), key="al_pick")
    if choice == "—":
        return
    alert = options[choice]
    st.markdown(f"**{alert['title']}**  \n{alert['message']}")
    if alert.get("meta"):
        st.json(alert["meta"])
    b1, b2, b3 = st.columns([1, 1, 2])
    if alert["status"] == "open" and b1.button("Reconocer", use_container_width=True):
        try:
            api.post(f"/api/alerts/{alert['id']}/ack")
        except Exception as exc:  # noqa: BLE001
            fail(exc)
        else:
            ui.flash("Alerta reconocida.")
    if alert["status"] != "closed":
        note = b3.text_input("Nota de cierre", key="al_note")
        if b2.button("Cerrar", use_container_width=True):
            _confirm_close(alert, note)


@st.dialog("Cerrar alerta")
def _confirm_close(alert: dict, note: str) -> None:
    st.write(f"¿Cerrar la alerta **{alert['title']}**?")
    st.caption("Quedará cerrada con la nota indicada y no volverá a generarse para la misma huella y periodo.")
    if note:
        st.caption(f"Nota: {note}")
    if st.button("Sí, cerrar", type="primary", use_container_width=True):
        try:
            state.client().post(f"/api/alerts/{alert['id']}/close", {"note": note or None})
        except Exception as exc:  # noqa: BLE001
            fail(exc)
        else:
            ui.flash("Alerta cerrada.")
    if st.button("Cancelar", use_container_width=True):
        st.rerun()
