# M13 · Administración: parámetros, estado del sistema y bandeja de correo.
from __future__ import annotations

import json

import streamlit as st

from core import state, ui
from views import fail, page


@page("M13", "Administración", "admin:config")
def render() -> None:
    api = state.client()
    ui.page_header(
        "M13 · Administración",
        "Parámetros y estado del sistema",
        "Los parámetros se guardan en la base y quedan auditados; el estado muestra conteos reales, versión y migración aplicada.",
    )

    try:
        status = api.get("/api/admin/status")
        settings = api.get("/api/admin/settings")
    except Exception as exc:  # noqa: BLE001
        fail(exc)
        return

    counts = status["counts"]
    ui.kpis(
        [
            {"label": "Observaciones", "value": ui.fmt_int(counts["observations"]), "hint": f"{counts['stations']} estaciones"},
            {"label": "Fuentes", "value": ui.fmt_int(counts["sources"]), "hint": f"{counts['variables']} variables"},
            {"label": "Cargas registradas", "value": ui.fmt_int(counts["ingest_batches"]), "hint": "lotes de archivo"},
            {"label": "Experimentos IA", "value": ui.fmt_int(counts["experiments"]), "hint": "registrados"},
            {"label": "Alertas abiertas", "value": ui.fmt_int(counts["alerts_open"]), "hint": "M15", "tone": "norm" if counts["alerts_open"] else "ok"},
            {"label": "Versión / migración", "value": f"{status['version']}", "hint": f"migración {status['migration']}"},
        ]
    )

    st.divider()
    ui.section("Preferencias de interfaz", "Se guardan en la tabla de configuración y aplican a todos los usuarios.")
    pref = ui.preferences()
    p1, p2 = st.columns([1, 1.4])
    compact = p1.checkbox("Reducir avisos de datos sintéticos", value=bool(pref.get("compact_synthetic", False)))
    provider_options = ["auto", "openai", "gemini", "mock"]
    provider = p2.selectbox(
        "Proveedor de IA",
        provider_options,
        index=provider_options.index(pref.get("llm_provider", "auto")) if pref.get("llm_provider", "auto") in provider_options else 0,
        key="admin_llm_provider",
    )
    if compact != bool(pref.get("compact_synthetic", False)) or provider != pref.get("llm_provider", "auto"):
        try:
            api.put("/api/preferences", {"compact_synthetic": compact, "llm_provider": provider})
        except Exception as exc:  # noqa: BLE001
            fail(exc)
        else:
            ui.invalidate_preferences()
            ui.flash("Preferencias guardadas.")

    st.divider()
    ui.section("Parámetros", "Edite el JSON y guarde. Cada cambio queda en la bitácora con el valor anterior y el nuevo.")
    for item in settings["items"]:
        with st.expander(f"{item['key']} · {item['description'] or 'sin descripción'}", expanded=False):
            raw = st.text_area("Valor (JSON)", value=json.dumps(item["value"], ensure_ascii=False, indent=2), height=130, key=f"set-{item['key']}")
            if st.button("Guardar", key=f"save-{item['key']}"):
                try:
                    parsed = json.loads(raw)
                except json.JSONDecodeError:
                    st.error("El valor no es JSON válido.")
                else:
                    if not isinstance(parsed, dict):
                        st.error("El valor debe ser un objeto JSON.")
                    else:
                        try:
                            api.put(f"/api/admin/settings/{item['key']}", {"value": parsed})
                        except Exception as exc:  # noqa: BLE001
                            fail(exc)
                        else:
                            ui.flash("Parámetro actualizado.")

    known = settings.get("known") or {}
    st.caption("Parámetros conocidos: " + " · ".join(f"`{k}`" for k in known))

    st.divider()
    ui.section("Bandeja de correo", "Con `EMAIL_BACKEND=outbox` los mensajes de recuperación no se envían: quedan aquí para revisión.")
    try:
        outbox = api.get("/api/admin/outbox", {"limit": 15})
    except Exception as exc:  # noqa: BLE001
        fail(exc)
        return
    if not outbox["items"]:
        ui.empty("La bandeja está vacía.")
    else:
        rows = [
            {
                "fecha": (m["created_at"] or "")[:19].replace("T", " "),
                "para": m["to_address"],
                "asunto": m["subject"],
                "estado": m["status"],
            }
            for m in outbox["items"]
        ]
        ui.table(
            rows,
            [
                {"key": "fecha", "label": "Fecha (UTC)", "kind": "text"},
                {"key": "para", "label": "Destinatario", "kind": "text"},
                {"key": "asunto", "label": "Asunto", "kind": "text"},
                {"key": "estado", "label": "Estado", "kind": "text"},
            ],
            number=1,
            title="Últimos correos",
            source="M13 · solo administradores; en producción se usa SMTP.",
            interpretation_data={
                "resumen": f"{len(rows)} mensajes recientes en la bandeja interna.",
                "hallazgos": ["Los mensajes de recuperación contienen enlaces de un solo uso."],
                "significado": "Permite verificar el flujo de recuperación sin servidor de correo.",
                "limitaciones": ["No sustituye un registro de entregas SMTP."],
            },
            key="outbox",
        )
