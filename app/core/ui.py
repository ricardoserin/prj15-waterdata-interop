# Componentes de interfaz: encabezados, tarjetas KPI, interpretación al pie,
# tablas y figuras exportables. Todo texto visible va en español (es-PE).
from __future__ import annotations

import hashlib
import html
import json
import re
from datetime import date, timedelta

import pandas as pd
import streamlit as st

from core import charts, excel

CSS = """
<style>
:root {
  --paper:#f2f4f1; --surface:#ffffff; --ink:#18262e; --ink2:#4a5a63; --ink3:#5b6a72;
  --rule:#d5dbd6; --river:#1f6a86; --river2:#154e64; --wash:#e3eff3;
  --norm:#b4421f; --normw:#f7e6df; --ok:#2f7d62; --okw:#e1f0e9; --ochre:#a86f16; --ochrew:#f6e8cd;
}
html, body, [class*="css"] { font-family: "Segoe UI", system-ui, -apple-system, sans-serif; }
.stApp { background: var(--paper); }
.block-container { padding-top: 3.4rem; padding-bottom: 3rem; max-width: 1240px; }
h1, h2, h3 { color: var(--ink); letter-spacing: -0.01em; }
p, li, label, span { color: var(--ink); }
a { color: var(--river); }

.prj-overline { display:flex; align-items:center; gap:.55rem; flex-wrap:wrap; font-size: .75rem; letter-spacing: .14em; text-transform: uppercase; color: var(--river); font-weight: 700; margin-bottom: .3rem; }
.prj-title { font-size: 1.95rem; line-height: 1.12; margin: 0 0 .3rem 0; color: var(--ink); font-weight: 750; }
.prj-sub { color: var(--ink2); font-size: .98rem; margin: 0 0 1.1rem 0; max-width: 78ch; }
.prj-rule { height:2px; background:linear-gradient(90deg,var(--river) 0 64px,var(--rule) 64px 100%); margin:.2rem 0 1.2rem 0; }

.prj-kpis { display:grid; grid-template-columns:repeat(auto-fit,minmax(148px,1fr)); gap:.65rem; margin:.2rem 0 1.1rem 0; }
.prj-kpi { background:var(--surface); border:1px solid var(--rule); border-top:3px solid var(--river); border-radius:4px; padding:.7rem .85rem .75rem; }
.prj-kpi.k-norm { border-top-color: var(--norm); }
.prj-kpi.k-ok { border-top-color: var(--ok); }
.prj-kpi.k-ochre { border-top-color: var(--ochre); }
.prj-kpi .k { display:block; font-size:.75rem; text-transform:uppercase; letter-spacing:.08em; color:var(--ink3); font-weight:700; }
.prj-kpi .v { display:block; font-size:1.6rem; font-weight:750; color:var(--ink); line-height:1.2; margin:.1rem 0; font-variant-numeric: tabular-nums; }
.prj-kpi .h { display:block; font-size:.78rem; color:var(--ink2); line-height:1.3; }

.prj-card { background:var(--surface); border:1px solid var(--rule); border-radius:4px; padding:1rem 1.1rem; }
.prj-figcap { font-size:.9rem; font-weight:700; color:var(--ink); margin:.9rem 0 .35rem 0; }
.prj-figcap .n { color:var(--river); }
.prj-src { font-size:.78rem; color:var(--ink3); margin:.15rem 0 .4rem 0; }

.prj-interp { background:var(--surface); border:1px solid var(--rule); border-left:4px solid var(--river); border-radius:3px; padding:.8rem 1rem .7rem; margin:.45rem 0 1.3rem 0; }
.prj-interp .hd { font-size:.75rem; font-weight:800; letter-spacing:.12em; text-transform:uppercase; color:var(--river); margin-bottom:.35rem; }
.prj-interp p { font-size:.86rem; line-height:1.45; margin:.3rem 0; color:var(--ink); }
.prj-interp ul { margin:.25rem 0 .45rem 1rem; padding:0; }
.prj-interp li { font-size:.85rem; line-height:1.4; margin:.12rem 0; }
.prj-interp p, .prj-interp li { max-width: 96ch; }
.prj-interp .lim { color:var(--ink2); font-size:.82rem; }

.prj-badge { display:inline-block; font-size:.75rem; font-weight:800; letter-spacing:.08em; text-transform:uppercase; padding:.16rem .45rem; border-radius:2px; }
.prj-badge.syn { background:var(--ochrew); color:#7a4e0b; border:1px solid #e2c891; }
.prj-badge.real { background:var(--okw); color:#1d5a45; border:1px solid #bfe0d2; }
.prj-badge.info { background:var(--wash); color:var(--river2); border:1px solid #c3dbe3; }

.prj-banner { background:var(--ochrew); border:1px solid #e2c891; border-left:4px solid var(--ochre); border-radius:3px; padding:.55rem .8rem; font-size:.8rem; color:#5d3d0c; margin:.2rem 0 1rem 0; }
.prj-note { background:var(--wash); border:1px solid #c3dbe3; border-left:4px solid var(--river); border-radius:3px; padding:.55rem .8rem; font-size:.8rem; color:var(--river2); margin:.3rem 0 .9rem 0; }
.prj-empty { background:var(--surface); border:1px dashed var(--rule); border-radius:4px; padding:1.6rem; text-align:center; color:var(--ink3); font-size:.9rem; }

.prj-user { background:var(--surface); border:1px solid var(--rule); border-radius:4px; padding:.6rem .7rem; margin-top:.4rem; }
.prj-user .n { font-weight:700; font-size:.86rem; color:var(--ink); }
.prj-user .r { font-size:.72rem; color:var(--river); text-transform:uppercase; letter-spacing:.06em; font-weight:700; }

div[data-testid="stDataFrame"] { border:1px solid var(--rule); border-radius:4px; }
div[data-testid="stDownloadButton"] button, div[data-testid="stButton"] button { border-radius:3px; }
.stTabs [data-baseweb="tab-list"] { gap: 1.2rem; }
.stTabs [data-baseweb="tab"] { font-size:.9rem; }

/* barra lateral */
section[data-testid="stSidebar"] { background:#18262e; border-right:1px solid #24363f; }
section[data-testid="stSidebar"] * { color:#d7e0e3; }
section[data-testid="stSidebar"] .prj-user { background:#20323b; border-color:#2c4550; }
section[data-testid="stSidebar"] .prj-user .n { color:#f2f6f7; }
section[data-testid="stSidebar"] .prj-user .r { color:#8fc4d4; }
section[data-testid="stSidebar"] hr { border-color:#2c4550; }
section[data-testid="stSidebar"] .prj-side-note { font-size:.75rem; color:#8fa1a8; line-height:1.35; }
section[data-testid="stSidebar"] div[data-testid="stButton"] button,
section[data-testid="stSidebar"] button[kind="secondary"] {
  background: transparent; border: 1px solid #5a7b8a; color: #d7e0e3;
}
section[data-testid="stSidebar"] div[data-testid="stButton"] button:hover,
section[data-testid="stSidebar"] button[kind="secondary"]:hover {
  border-color: #8fc4d4; color: #ffffff; background: #20323b;
}
section[data-testid="stSidebar"] a[aria-current="page"] { background:#24363f; }

/* Campos: borde visible, placeholder legible y foco propio (AA). */
.stApp div[data-baseweb="input"],
.stApp div[data-baseweb="select"] > div,
.stApp div[data-baseweb="textarea"] { border-color:#7f8c86 !important; }
.stApp input::placeholder,
.stApp textarea::placeholder { color:#5b6a72 !important; opacity:1; }
.stApp :focus-visible { outline:2px solid #1f6a86 !important; outline-offset:2px; box-shadow:none !important; }
section[data-testid="stSidebar"] :focus-visible { outline-color:#8fc4d4 !important; }

/* Botones deshabilitados: conservan el atenuado del propio botón. */
.stApp button:disabled,
.stApp button:disabled * { color:inherit; }

/* Descargas con objetivo táctil suficiente. */
.stApp div[data-testid="stDownloadButton"] button { min-height:44px; padding:0 14px; }

/* Texto solo para lectores de pantalla (resúmenes de tablas en fichas). */
.visually-hidden { position:absolute !important; width:1px; height:1px; overflow:hidden; clip:rect(0 0 0 0); white-space:nowrap; }

/* Filtros activos como chips legibles. */
.prj-chips { display:flex; flex-wrap:wrap; gap:.35rem; align-items:center; padding:.15rem 0; }
.prj-chip { background:var(--wash); color:var(--river2); border:1px solid #c3dbe3; border-radius:999px; padding:.12rem .55rem; font-size:.75rem; }
.prj-chip b { font-weight:700; }

/* Tablas como fichas: alternativa accesible y legible en móvil. */
.prj-cardrow { background:var(--surface); border:1px solid var(--rule); border-radius:4px; padding:.6rem .75rem; margin:.35rem 0; }
.prj-cardrow__n { font-size:.75rem; text-transform:uppercase; letter-spacing:.08em; color:var(--ink3); font-weight:700; margin-bottom:.2rem; }
.prj-cardrow dl { display:grid; grid-template-columns:minmax(96px,max-content) 1fr; gap:.15rem .8rem; margin:0; }
.prj-cardrow dt { font-size:.78rem; color:var(--ink2); }
.prj-cardrow dd { margin:0; font-size:.9rem; color:var(--ink); overflow-wrap:anywhere; }

/* botones primarios: el azul de hidrografía lleva siempre el rótulo en blanco.
   La regla global p/li/label/span teñía de tinta el <p> que Streamlit dibuja
   dentro del botón (el color blanco del botón solo se heredaba). Se excluyen
   el estado pulsado y el deshabilitado, donde Streamlit usa fondo claro. */
button[kind="primary"]:not(:disabled):not(:active) *,
button[kind="primaryFormSubmit"]:not(:disabled):not(:active) *,
button[data-testid="stBaseButton-primary"]:not(:disabled):not(:active) *,
button[data-testid="stBaseButton-primaryFormSubmit"]:not(:disabled):not(:active) * { color:#ffffff; }

/* etiquetas del multiselect: el tema las pinta en azul con color blanco, pero la
   regla global span/… oscurecía su rótulo y la «×». Se hereda el color de la
   etiqueta para conservar también sus estados (hover, deshabilitado). */
[data-baseweb="tag"] span { color: inherit; }
</style>
"""

_NUMBER_RE = re.compile(r"[^0-9]")
_FLASH_KEY = "_prj_flash"


def flash(text: str, kind: str = "success") -> None:
    """Aviso que sobrevive al rerun: los st.success emitidos antes de st.rerun se pierden."""
    st.session_state.setdefault(_FLASH_KEY, []).append((kind, text))
    st.rerun()


def _render_flash() -> None:
    for kind, text in st.session_state.pop(_FLASH_KEY, []):
        getattr(st, kind, st.success)(text)


def inject_css() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def compact_mode() -> bool:
    """Modo presentación: reduce los avisos, sin ocultar el origen de los datos."""
    return bool(preferences().get("compact_synthetic", False))


def page_header(module: str, title: str, subtitle: str | None = None, *, synthetic: bool = False) -> None:
    if synthetic and compact_mode():
        badge = '<span class="prj-badge syn" style="padding:.14rem .4rem;font-size:.75rem;letter-spacing:.05em;">sintético</span>'
    elif synthetic:
        badge = '<span class="prj-badge syn">Datos sintéticos</span>'
    else:
        badge = ""
    st.markdown(
        f'<div class="prj-overline">{html.escape(module)} {badge}</div>'
        f'<h1 class="prj-title">{html.escape(title)}</h1>'
        + (f'<p class="prj-sub">{html.escape(subtitle)}</p>' if subtitle else "")
        + '<div class="prj-rule"></div>',
        unsafe_allow_html=True,
    )
    _render_flash()


def period_filter(
    use_container,
    date_container,
    *,
    use_key: str,
    range_key: str,
    label: str = "Periodo (desde / hasta)",
) -> tuple[date | None, date | None]:
    """Filtro de periodo único: valida extremos, evita rangos invertidos y muestra el rango aplicado.

    Devuelve (desde, hasta_exclusivo) o (None, None) si el filtro está desactivado o incompleto.
    """
    if not use_container.checkbox("Filtrar por periodo", key=use_key):
        return None, None
    rng = date_container.date_input(label, value=(date(2021, 1, 1), date.today()), key=range_key)
    if not (isinstance(rng, (tuple, list)) and len(rng) == 2):
        st.warning("Elija la fecha inicial y la final; mientras tanto el periodo no se aplica.")
        return None, None
    start, end = rng
    if start > end:
        st.error("La fecha inicial no puede ser posterior a la fecha final.")
        return None, None
    st.caption(f"Periodo aplicado: {start:%d/%m/%Y} – {end:%d/%m/%Y}")
    return start, end + timedelta(days=1)


def filter_chips(active: list[tuple[str, str]], *, clear_keys: tuple[str, ...], page_key: str | None = None) -> None:
    """Chips de filtros activos + «Limpiar filtros»; reinicia la paginación indicada."""
    col_chips, col_clear = st.columns([4, 1])
    if active:
        chips = "".join(
            f'<span class="prj-chip"><b>{html.escape(label)}:</b> {html.escape(value)}</span>' for label, value in active
        )
        col_chips.markdown(
            f'<div class="prj-chips" role="list" aria-label="Filtros activos">{chips}</div>',
            unsafe_allow_html=True,
        )
    if col_clear.button("Limpiar filtros", key=f"clear-{clear_keys[0]}", use_container_width=True):
        for key in clear_keys:
            st.session_state.pop(key, None)
        if page_key:
            st.session_state[page_key] = 1
        st.rerun()


def section(title: str, subtitle: str | None = None) -> None:
    st.markdown(
        f'<h3 style="margin:1.2rem 0 .2rem 0;font-size:1.12rem;">{html.escape(title)}</h3>'
        + (f'<p style="color:#4a5a63;font-size:.85rem;margin:0 0 .5rem 0;">{html.escape(subtitle)}</p>' if subtitle else ""),
        unsafe_allow_html=True,
    )


def synthetic_banner(share: float | None = None) -> None:
    if compact_mode():
        return
    detail = f" El {share * 100:.0f} % de los registros visibles es sintético." if share else ""
    st.markdown(
        f'<div class="prj-banner"><b>Datos sintéticos.</b> Los registros marcados provienen de la semilla reproducible '
        f"del PRJ-15 y sirven para demostrar el sistema; no son evidencia científica.{detail}</div>",
        unsafe_allow_html=True,
    )


def note(text: str) -> None:
    st.markdown(f'<div class="prj-note">{text}</div>', unsafe_allow_html=True)


def empty(text: str) -> None:
    st.markdown(f'<div class="prj-empty">{html.escape(text)}</div>', unsafe_allow_html=True)


def fmt_int(value: float | int | None) -> str:
    if value is None:
        return "—"
    return f"{value:,.0f}".replace(",", " ")


def fmt_pct(value: float | None, decimals: int = 1) -> str:
    return "—" if value is None else f"{value * 100:.{decimals}f} %"


def kpis(items: list[dict]) -> None:
    blocks = []
    for item in items:
        tone = {"norm": "k-norm", "ok": "k-ok", "ochre": "k-ochre"}.get(item.get("tone", ""), "")
        blocks.append(
            f'<div class="prj-kpi {tone}"><span class="k">{html.escape(item["label"])}</span>'
            f'<span class="v">{html.escape(str(item["value"]))}</span>'
            f'<span class="h">{html.escape(item.get("hint", ""))}</span></div>'
        )
    st.markdown(f'<div class="prj-kpis">{"".join(blocks)}</div>', unsafe_allow_html=True)


def interpretation(data: dict | None, *, title: str = "Interpretación y explicabilidad") -> None:
    if not data:
        return
    resumen = html.escape(str(data.get("resumen", "")))
    hallazgos = "".join(f"<li>{html.escape(str(h))}</li>" for h in data.get("hallazgos", []) if h)
    significado = html.escape(str(data.get("significado", "")))
    limitaciones = "".join(f"<li>{html.escape(str(h))}</li>" for h in data.get("limitaciones", []) if h)
    st.markdown(
        f'<div class="prj-interp"><div class="hd">{html.escape(title)}</div>'
        f"<p>{resumen}</p>"
        + (f"<ul>{hallazgos}</ul>" if hallazgos else "")
        + (f"<p><b>Qué significa.</b> {significado}</p>" if significado else "")
        + (f'<div class="lim"><b>Limitaciones.</b><ul>{limitaciones}</ul></div>' if limitaciones else "")
        + "</div>",
        unsafe_allow_html=True,
    )


# --------------------------------------------------------------------------- #
# Figuras: se generan una vez por contenido y se cachean en bytes (PNG/SVG/PDF)
# --------------------------------------------------------------------------- #
@st.cache_data(show_spinner=False, max_entries=48)
def _figure_exports(kind: str, payload_json: str) -> dict[str, bytes]:
    payload = json.loads(payload_json)
    builders = {
        "timeseries": charts.timeseries,
        "exceedances": charts.exceedances,
        "station_map": charts.station_map,
        "histogram": charts.histogram,
        "correlation": charts.correlation_heatmap,
        "confusion": charts.confusion_matrices,
        "roc": charts.roc_curves,
        "pr": charts.pr_curves,
        "cv_box": charts.cv_box,
        "shap": charts.shap_bar,
        "permutation": charts.permutation_bar,
        "pdp": charts.pdp_curves,
        "optuna_history": charts.optuna_history,
        "optuna_importance": charts.optuna_importance,
    }
    if kind not in builders:
        raise ValueError(f"Figura desconocida: {kind}")
    return charts.save_all(builders[kind](payload))


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:50] or "figura"


def figure(
    kind: str,
    payload: dict,
    *,
    number: int,
    title: str,
    source: str,
    data: dict | None = None,
    key: str | None = None,
    download: bool = True,
) -> None:
    payload_json = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
    exports = _figure_exports(kind, payload_json)
    st.markdown(
        f'<div class="prj-figcap"><span class="n">Figura {number}.</span> {html.escape(title)}</div>',
        unsafe_allow_html=True,
    )
    st.image(exports["png"], use_container_width=True)
    if download:
        cols = st.columns([1.45, 1.45, 1.45, 2.6])
        base = f"figura-{number:02d}-{_slug(title)}"
        cols[0].download_button("Descargar PNG", exports["png"], f"{base}.png", "image/png", key=f"{key or number}-png", help="PNG a 600 dpi")
        cols[1].download_button("Descargar SVG", exports["svg"], f"{base}.svg", "image/svg+xml", key=f"{key or number}-svg", help="Vectorial editable")
        cols[2].download_button("Descargar PDF", exports["pdf"], f"{base}.pdf", "application/pdf", key=f"{key or number}-pdf", help="Vectorial para impresión")
    st.markdown(f'<div class="prj-src">{html.escape(source)}</div>', unsafe_allow_html=True)
    interpretation(data)
    ai_explain({"kind": "figura", "title": title, "source": source, "interpretation": data}, key or f"fig-{number}")


# --------------------------------------------------------------------------- #
# Tablas: visor + XLSX con hojas Datos / Interpretación / Metadatos
# --------------------------------------------------------------------------- #
@st.cache_data(show_spinner=False, max_entries=32)
def _xlsx(cache_key: str, payload_json: str) -> bytes:
    return excel.workbook_bytes(**json.loads(payload_json))


def table(
    rows: list[dict],
    columns: list[dict],
    *,
    number: int | None = None,
    title: str,
    source: str,
    interpretation_data: dict | None = None,
    notes: list[str] | None = None,
    synthetic: bool = False,
    key: str,
    height: int | None = None,
    reading_guide: list[str] | None = None,
    show_index: bool = False,
    export_columns: list[dict] | None = None,
) -> None:
    label = f"<span class='n'>Tabla {number}.</span> " if number else ""
    st.markdown(f'<div class="prj-figcap">{label}{html.escape(title)}</div>', unsafe_allow_html=True)

    headers = [_header(col) for col in columns]
    frame = pd.DataFrame([{h: _display_value(r.get(c["key"]), c) for h, c in zip(headers, columns)} for r in rows])
    if st.session_state.get("prj_cards"):
        shown = rows[:30]
        _table_cards(shown, columns, title=title, number=number, total=len(rows))
        if len(rows) > len(shown):
            st.caption(f"Vista de tarjetas: se muestran {len(shown)} de {len(rows)} filas. Descargue el XLSX para el detalle completo.")
    else:
        st.dataframe(frame, use_container_width=True, hide_index=not show_index, height=height)

    payload = {
        "title": title,
        "columns": export_columns or columns,
        "rows": rows,
        "source": source,
        "notes": notes or [],
        "interpretation": interpretation_data,
        "synthetic": synthetic,
        "reading_guide": reading_guide or [],
        "figure_label": f"Tabla {number}" if number else None,
    }
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True, default=str, ensure_ascii=False).encode()).hexdigest()[:16]
    data = _xlsx(digest, json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str))
    st.download_button(
        "Descargar tabla en Excel (.xlsx)",
        data,
        excel.filename(title),
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        key=f"xlsx-{key}",
    )
    st.markdown(f'<div class="prj-src">{html.escape(source)}</div>', unsafe_allow_html=True)
    interpretation(interpretation_data)
    ai_explain({"kind": "tabla", "title": title, "source": source, "interpretation": interpretation_data}, key)


def _header(col: dict) -> str:
    return f"{col['label']} ({col['unit']})" if col.get("unit") else col["label"]


def _table_cards(rows: list[dict], columns: list[dict], *, title: str, number: int | None, total: int | None = None) -> None:
    """Vista de fichas: semántica de lista de definiciones, legible en pantallas estrechas."""
    label = f"Tabla {number}. " if number else ""
    st.markdown(
        f'<p class="visually-hidden">{html.escape(label + title)}. {len(rows)} de {total or len(rows)} filas en formato de fichas.</p>',
        unsafe_allow_html=True,
    )
    for index, row in enumerate(rows, 1):
        parts = []
        for col in columns:
            value = _display_value(row.get(col["key"]), col)
            text = "—" if value is None or value == "" else value
            parts.append(f"<dt>{html.escape(_header(col))}</dt><dd>{html.escape(str(text))}</dd>")
        st.markdown(
            f'<div class="prj-cardrow"><div class="prj-cardrow__n">Fila {index}</div><dl>{"".join(parts)}</dl></div>',
            unsafe_allow_html=True,
        )


def _display_value(value, col: dict):
    if value is None:
        return ""
    if col.get("kind") == "percent" and isinstance(value, (int, float)):
        return round(value * 100, int(col.get("decimals", 1)))
    if col.get("kind") == "datetime" and isinstance(value, str):
        return value.replace("T", " ")[:16]
    return value


def status(ok: bool, text: str) -> None:
    tone = "Correcto" if ok else "Error"
    icon = "✅" if ok else "⛔"
    st.markdown(
        f'<div class="prj-note" role="status" style="border-left-color:{"#2f7d62" if ok else "#b4421f"};'
        f'background:{"#e1f0e9" if ok else "#f7e6df"};">'
        f"<b>{icon} {tone}:</b> {html.escape(text)}</div>",
        unsafe_allow_html=True,
    )


# --------------------------------------------------------------------------- #
# Preferencias de interfaz (persistidas) y modelo de lenguaje externo
# --------------------------------------------------------------------------- #
def preferences() -> dict:
    if "preferences" in st.session_state:
        return st.session_state["preferences"]
    try:
        from core import state

        st.session_state["preferences"] = state.client().get("/api/preferences")
    except Exception:  # noqa: BLE001
        st.session_state["preferences"] = {
            "compact_synthetic": False,
            "llm_provider": "auto",
            "llm": {"configured": False, "provider": None, "model": None, "available": {}, "max_tokens": 0, "timeout_seconds": 0},
        }
    return st.session_state["preferences"]


def invalidate_preferences() -> None:
    st.session_state.pop("preferences", None)


def llm_status() -> dict:
    return preferences().get("llm") or {"configured": False, "provider": None}


def llm_configured() -> bool:
    return bool(llm_status().get("configured"))


def llm_provider() -> str:
    return str(preferences().get("llm_provider", "auto"))


def ai_explain(context: dict, key: str) -> None:
    """Botón «Explicar con IA» bajo una figura o tabla, solo si hay proveedor configurado."""
    if not llm_configured():
        return
    result_key = f"ai_{key}"
    if st.button("Explicar con IA", key=f"ai-btn-{key}"):
        with st.spinner("Consultando al modelo…"):
            try:
                from core import state

                result = state.client().post(
                    "/api/llm/narrate",
                    {"context": context, "kind": context.get("kind", "figura"), "provider": llm_provider()},
                    timeout=90,
                )
                st.session_state[result_key] = result
            except Exception as exc:  # noqa: BLE001
                st.session_state[result_key] = {"error": str(exc)}
    result = st.session_state.get(result_key)
    if not result:
        return
    if result.get("error"):
        st.caption(f"No se pudo generar: {result['error']}")
        return
    st.markdown(
        f'<div class="prj-interp" style="border-left-color:#8a5cf5;"><div class="hd">Explicación generada por modelo '
        f'({result.get("provider")} · {result.get("model")})</div>'
        f'<p>{html.escape(result.get("text", ""))}</p></div>',
        unsafe_allow_html=True,
    )
