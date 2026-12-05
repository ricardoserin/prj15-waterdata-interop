# PRJ-15 · Interop Ambiental — aplicación Streamlit (H1).
# Ejecutar: streamlit run streamlit_app.py
from __future__ import annotations

from pathlib import Path

import streamlit as st

from core import state, ui
from views import account, admin, alerts, assistant, audit, catalog, eda, ingest, lab, login, observations, panorama, reports, users

st.set_page_config(
    page_title="Interop Ambiental · PRJ-15",
    page_icon="🌊",
    layout="wide",
    initial_sidebar_state="expanded",
    menu_items={"About": "PRJ-15 · Infraestructura interoperable de datos ambientales con IA explicable."},
)

ui.inject_css()

if not state.is_authenticated():
    flash = st.session_state.pop("flash", None)
    if flash:
        st.info(flash)
    login.render()
    st.stop()

me = state.me() or {}
forced = state.must_change_password()

if forced:
    st.logo(str(Path(__file__).parent / "assets" / "logo.svg"), size="large")
    with st.sidebar:
        st.caption("Cambio de contraseña obligatorio")
        if st.button("Cerrar sesión", use_container_width=True):
            state.logout()
            st.rerun()
    account.render()
    st.stop()

pages = []
if state.can_any("dashboard:scientific", "dashboard:operational", "dashboard:executive"):
    pages.append(st.Page(panorama.render, title="Panorama", icon=":material/insights:", url_path="panorama", default=True))
if state.can("sources:read") or state.can("stations:read"):
    pages.append(st.Page(catalog.render, title="Catálogo", icon=":material/library_books:", url_path="catalogo"))
if state.can("eda:read"):
    pages.append(st.Page(eda.render, title="EDA", icon=":material/query_stats:", url_path="eda"))
if state.can("ml:read"):
    pages.append(st.Page(lab.render, title="Laboratorio IA", icon=":material/science:", url_path="laboratorio"))
if state.can("data:read"):
    pages.append(st.Page(assistant.render, title="Asistente", icon=":material/forum:", url_path="asistente"))
if state.can("reports:generate"):
    pages.append(st.Page(reports.render, title="Reportes", icon=":material/description:", url_path="reportes"))
if state.can("data:import"):
    pages.append(st.Page(ingest.render, title="Ingesta", icon=":material/upload_file:", url_path="ingesta"))
if state.can("data:read"):
    pages.append(st.Page(observations.render, title="Observaciones", icon=":material/table_rows:", url_path="observaciones"))
if state.can("users:read"):
    pages.append(st.Page(users.render, title="Usuarios y roles", icon=":material/manage_accounts:", url_path="usuarios"))
if state.can("audit:read"):
    pages.append(st.Page(audit.render, title="Bitácora", icon=":material/history:", url_path="bitacora"))
if state.can("alerts:read"):
    pages.append(st.Page(alerts.render, title="Alertas", icon=":material/notifications_active:", url_path="alertas"))
if state.can("admin:config"):
    pages.append(st.Page(admin.render, title="Administración", icon=":material/settings:", url_path="administracion"))
pages.append(st.Page(account.render, title="Mi cuenta", icon=":material/badge:", url_path="cuenta"))

st.logo(str(Path(__file__).parent / "assets" / "logo.svg"), size="large")
nav = st.navigation(pages, position="sidebar")

with st.sidebar:
    st.divider()
    st.markdown(
        f'<div class="prj-user"><div class="n">{me.get("full_name", "")}</div>'
        f'<div class="r">{me.get("role", {}).get("name", "")}</div>'
        f'<div style="font-size:.72rem;color:#8fa1a8;margin-top:.3rem;">{me.get("username", "")} · {len(me.get("permissions") or [])} permisos</div></div>',
        unsafe_allow_html=True,
    )
    st.toggle(
        "Vista de tarjetas en tablas",
        key="prj_cards",
        help="Muestra las tablas como fichas, más cómodas en pantallas estrechas.",
    )
    if st.button("Cerrar sesión", use_container_width=True, key="logout"):
        state.logout()
        st.rerun()
    st.markdown(
        '<p class="prj-side-note" style="margin-top:1rem;">Los datos sintéticos están marcados en cada vista. '
        "La entrada y salida de cada módulo se registra en la bitácora.</p>",
        unsafe_allow_html=True,
    )

try:
    nav.run()
except Exception as exc:  # noqa: BLE001 — última barrera para no romper la sesión
    st.error(f"Error inesperado en la página: {exc}")
    st.caption("El detalle quedó en la bitácora y en los logs del servicio.")
