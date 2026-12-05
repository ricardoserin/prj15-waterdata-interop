# M12 · Bitácora: consulta filtrada, verificación de la cadena de hash y exportación.
from __future__ import annotations

import math
from datetime import date, timedelta

import streamlit as st

from core import state, ui
from views import fail, page

MODULES = {
    "M01": "Autenticación y usuarios",
    "M02": "Catálogo",
    "M03": "Conectores",
    "M04": "Normalización y datos",
    "M05": "Calidad",
    "M06": "Metadatos y linaje",
    "M07": "EDA",
    "M08": "Laboratorio IA",
    "M09": "Explicabilidad",
    "M10": "Dashboard",
    "M11": "Exportación e informes",
    "M12": "Bitácora",
    "M13": "Administración",
    "M15": "Alertas",
    "SYS": "Sistema",
}
OUTCOMES = {"success": "Correcto", "denied": "Denegado", "failure": "Fallo"}
PAGE_SIZE = 50


@page("M12", "Bitácora", "audit:read")
def render() -> None:
    api = state.client()
    ui.page_header(
        "M12 · Auditoría",
        "Bitácora de operaciones",
        "Cada evento guarda usuario, rol, módulo, operación, resultado y la solicitud que lo originó. "
        "Los registros son inmutables y se encadenan con SHA-256.",
    )

    c1, c2, c3 = st.columns([1.5, 1.1, 1.2])
    module = c1.selectbox("Módulo", ["—"] + list(MODULES), format_func=lambda m: "Todos" if m == "—" else f"{m} · {MODULES[m]}", key="a_module")
    outcome = c2.selectbox("Resultado", ["—"] + list(OUTCOMES), format_func=lambda o: "Todos" if o == "—" else OUTCOMES[o], key="a_outcome")
    username = c3.text_input("Usuario", key="a_user")
    c4, c5, c6 = st.columns([1.1, 1.2, 1.6])
    correlation = c5.text_input("Request / correlación", key="a_corr")
    date_from, date_to = ui.period_filter(c4, c6, use_key="a_use_period", range_key="a_range", label="Periodo")
    active: list[tuple[str, str]] = []
    if module != "—":
        active.append(("Módulo", MODULES.get(module, module)))
    if outcome != "—":
        active.append(("Resultado", OUTCOMES.get(outcome, outcome)))
    if username:
        active.append(("Usuario", username))
    if correlation:
        active.append(("Correlación", correlation))
    if date_from:
        active.append(("Periodo", f"{date_from:%d/%m/%Y} – {(date_to - timedelta(days=1)):%d/%m/%Y}"))
    ui.filter_chips(
        active,
        clear_keys=("a_module", "a_outcome", "a_user", "a_use_period", "a_corr", "a_range", "a_page"),
        page_key="a_page",
    )
    signature = (module, outcome, username, correlation, date_from, date_to)
    if st.session_state.get("_a_sig") != signature:
        st.session_state["_a_sig"] = signature
        st.session_state["a_page"] = 1

    page_no = max(1, int(st.session_state.get("a_page", 1)))
    params = {
        "module": None if module == "—" else module,
        "outcome": None if outcome == "—" else outcome,
        "username": username or None,
        "correlation": correlation or None,
        "from": date_from.isoformat() if date_from else None,
        "to": date_to.isoformat() if date_to else None,
        "limit": PAGE_SIZE,
        "offset": (page_no - 1) * PAGE_SIZE,
    }
    try:
        data = api.get("/api/audit/events", params)
    except Exception as exc:  # noqa: BLE001
        fail(exc)
        return

    total = data["total"]
    pages = max(1, math.ceil(total / PAGE_SIZE))
    if page_no > pages:
        page_no = pages
        st.session_state["a_page"] = pages
        params["offset"] = (page_no - 1) * PAGE_SIZE
        data = api.get("/api/audit/events", params)
    items = data["items"]

    failures = sum(1 for e in items if e["outcome"] != "success")
    ui.kpis(
        [
            {"label": "Eventos filtrados", "value": ui.fmt_int(total), "hint": f"página {page_no} de {pages}"},
            {"label": "Con fallo o denegación", "value": ui.fmt_int(failures), "hint": "en la página", "tone": "norm" if failures else "ok"},
            {"label": "Módulos con actividad", "value": ui.fmt_int(len({e["module"] for e in items})), "hint": "en la página"},
            {"label": "Duración media", "value": f"{sum(e['duration_ms'] for e in items) / max(len(items), 1):.0f} ms", "hint": "de la solicitud"},
        ]
    )

    rows = [
        {
            "started": e["started_at"],
            "user": e.get("username") or "—",
            "role": e.get("role") or "—",
            "module": e["module"],
            "operation": e["operation"],
            "outcome": OUTCOMES.get(e["outcome"], e["outcome"]),
            "status": e.get("status_code"),
            "ms": e["duration_ms"],
            "resource": f"{e.get('resource_type') or ''} {e.get('resource_id') or ''}".strip() or "—",
            "request": (e.get("request_id") or "—")[:10],
        }
        for e in items
    ]
    ui.table(
        rows,
        [
            {"key": "started", "label": "Inicio (UTC)", "kind": "datetime"},
            {"key": "user", "label": "Usuario", "kind": "text"},
            {"key": "role", "label": "Rol", "kind": "text"},
            {"key": "module", "label": "Módulo", "kind": "text"},
            {"key": "operation", "label": "Operación", "kind": "text"},
            {"key": "outcome", "label": "Resultado", "kind": "text"},
            {"key": "ms", "label": "Duración", "unit": "ms", "kind": "integer"},
            {"key": "resource", "label": "Recurso", "kind": "text"},
        ],
        export_columns=[
            {"key": "started", "label": "Inicio (UTC)", "kind": "datetime"},
            {"key": "user", "label": "Usuario", "kind": "text"},
            {"key": "role", "label": "Rol", "kind": "text"},
            {"key": "module", "label": "Módulo", "kind": "text"},
            {"key": "operation", "label": "Operación", "kind": "text"},
            {"key": "outcome", "label": "Resultado", "kind": "text"},
            {"key": "status", "label": "HTTP", "kind": "integer"},
            {"key": "ms", "label": "Duración", "unit": "ms", "kind": "integer"},
            {"key": "resource", "label": "Recurso", "kind": "text"},
            {"key": "request", "label": "Solicitud", "kind": "text"},
        ],
        number=1,
        title=f"Eventos de bitácora · página {page_no} de {pages}",
        source=f"Fuente: M12 · {len(items)} eventos visibles de {total:,} · orden: más reciente primero.",
        interpretation_data={
            "resumen": f"Se muestran {len(items)} de {total:,} eventos; {failures} corresponden a fallos o accesos denegados.",
            "hallazgos": [
                f"{len({e['module'] for e in items})} módulos distintos aparecen en esta página.",
                "Cada evento enlaza su hash con el anterior: alterar una fila rompe la cadena.",
            ],
            "significado": "La bitácora permite reconstruir quién hizo qué y cuándo, incluida la entrada y salida de cada módulo desde la interfaz.",
            "limitaciones": [
                "El registro se escribe en la misma transacción que la operación solo en parte: un fallo total del proceso puede perder el evento.",
                "IP y agente de usuario se almacenan truncados; no sustituyen un SIEM.",
            ],
        },
        key=f"audit-{page_no}-{total}",
    )

    nav1, nav2, nav3, nav4 = st.columns([1, 1, 2.6, 1.9])
    if nav1.button("← Anterior", disabled=page_no <= 1, use_container_width=True, key="a_prev"):
        st.session_state["a_page"] = page_no - 1
        st.rerun()
    if nav2.button("Siguiente →", disabled=page_no >= pages, use_container_width=True, key="a_next"):
        st.session_state["a_page"] = page_no + 1
        st.rerun()
    nav3.caption(f"Página {page_no} de {pages}")

    if state.can("audit:export"):
        try:
            csv_bytes, _ = api.get_bytes("/api/audit/events/export.csv", params)
            nav4.download_button("Exportar CSV", csv_bytes, "bitacora.csv", "text/csv", key="a_csv")
        except Exception as exc:  # noqa: BLE001
            nav4.caption(str(exc)[:120])

    st.divider()
    ui.section("Integridad de la cadena", "Recalcula el hash de cada evento y verifica el enlace con el anterior.")
    if state.can("audit:verify"):
        if st.button("Verificar cadena completa", type="primary"):
            try:
                result = api.post("/api/audit/verify")
            except Exception as exc:  # noqa: BLE001
                fail(exc)
            else:
                if result["ok"]:
                    ui.status(True, f"Cadena íntegra: {result['checked']:,} eventos verificados. {result['detail']}")
                else:
                    ui.status(False, f"Cadena rota en el evento {result['first_broken_id']}: {result['detail']}")
                st.code(
                    f"ancla: {result['anchor_hash']}\n"
                    f"ancorada en génesis: {'sí' if result['anchored_at_genesis'] else 'no (hubo retención)'}\n"
                    f"eventos revisados: {result['checked']}",
                    language="text",
                )
    else:
        st.caption("Su rol no incluye la verificación de integridad (audit:verify).")
