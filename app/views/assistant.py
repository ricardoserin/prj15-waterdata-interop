# M09 · Asistente de consulta en lenguaje natural (OpenAI/Gemini).
from __future__ import annotations

import pandas as pd
import streamlit as st

from core import state, ui
from views import fail, page


def _show_answer(result: dict) -> None:
    st.markdown(
        f'<div class="prj-interp" style="border-left-color:#8a5cf5;"><div class="hd">Respuesta generada por modelo '
        f'({result.get("provider")} · {result.get("model")})</div>'
        f'<p>{result.get("answer", "")}</p></div>',
        unsafe_allow_html=True,
    )
    if result.get("used_fallback"):
        st.caption("El modelo no respondió en la redacción final; se usó el resumen determinista de los datos.")

    plan = result.get("plan") or {}
    st.caption(
        f"Consulta ejecutada: {plan.get('intent')} · variable {plan.get('variable') or '—'} · "
        f"estación {plan.get('station') or '—'} · origen {plan.get('origin')} · {plan.get('months')} meses."
    )

    table = result.get("table") or {}
    if table.get("rows"):
        frame = pd.DataFrame(table["rows"])
        st.dataframe(frame, use_container_width=True, hide_index=True)
        st.caption("Los datos anteriores provienen del backend; el modelo solo los redactó.")

EXAMPLES = [
    "¿Cuántas observaciones hay y cuántas estaciones?",
    "¿Qué parámetro tiene más excedencias del ECA?",
    "¿Cómo evoluciona la DBO5 en el último año?",
    "¿Cuáles son las fuentes y su nivel de verificación?",
    "¿Qué alertas críticas hay abiertas?",
    "Muéstrame las últimas observaciones de pH",
]


@page("M09", "Asistente", "data:read")
def render() -> None:
    api = state.client()
    ui.page_header(
        "M09 · Lenguaje natural",
        "Asistente de consulta",
        "Pregunte en español. El modelo propone una consulta de una lista cerrada, el backend la ejecuta sobre la base "
        "y luego el modelo redacta la respuesta con esas cifras. No se ejecuta SQL generado por el modelo.",
    )

    status = ui.llm_status()
    if not status.get("configured"):
        ui.note(
            "No hay proveedor de lenguaje configurado. Añada `OPENAI_API_KEY` o `GEMINI_API_KEY` al `.env` del backend "
            "y reinícielo con `docker compose up -d backend`."
        )
        st.code("LLM_PROVIDER=auto\nOPENAI_API_KEY=sk-...\n# o\nGEMINI_API_KEY=...\nLLM_MAX_TOKENS=700", language="text")
        return

    st.caption(f"Proveedor activo: **{status['provider']}** · modelo **{status['model']}**")

    example = st.selectbox("Ejemplos", ["Escriba su pregunta…"] + EXAMPLES, key="ass_example")
    default = "" if example == "Escriba su pregunta…" else example

    question = st.text_area("Pregunta", value=default, height=80, max_chars=500, key="ass_question")
    submitted = st.button("Preguntar", type="primary")

    if submitted:
        if not question.strip():
            st.warning("Escriba una pregunta.")
        else:
            try:
                with st.spinner("Consultando…"):
                    result = api.post("/api/llm/ask", {"question": question.strip(), "provider": ui.llm_provider()}, timeout=180)
            except Exception as exc:  # noqa: BLE001
                fail(exc)
            else:
                _show_answer(result)
