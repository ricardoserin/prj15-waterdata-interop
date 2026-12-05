# Ingreso (M01). Sin sesión no se muestra ninguna otra página.
from __future__ import annotations

import os

import httpx
import streamlit as st

from core import state, ui
from core.api import ApiError

DEMO_ROLES = [
    ("admin", "Administrador"),
    ("investigador", "Investigador"),
    ("analista", "Analista ambiental"),
    ("operador", "Operador de datos"),
    ("auditor", "Auditor"),
    ("directivo", "Directivo"),
    ("consulta", "Usuario de consulta"),
]


def render() -> None:
    left, right = st.columns([1.05, 1], gap="large")

    with left:
        st.markdown(
            '<div class="prj-overline">PRJ-15 · Infraestructura interoperable</div>'
            '<h1 class="prj-title" style="font-size:2.35rem;">Datos ambientales que se pueden comparar, '
            "trazar y explicar.</h1>"
            '<p class="prj-sub">Plataforma de integración de fuentes peruanas con metadatos, control de calidad y '
            "modelos de apoyo a decisiones con explicabilidad. El acceso a cada módulo queda en la bitácora.</p>",
            unsafe_allow_html=True,
        )
        c1, c2, c3 = st.columns(3)
        for col, value, label in ((c1, "4", "fuentes catalogadas"), (c2, "7", "roles"), (c3, "3", "formatos de informe")):
            col.markdown(
                f'<div class="prj-kpi"><span class="k">{label}</span><span class="v">{value}</span></div>',
                unsafe_allow_html=True,
            )
        st.markdown(
            '<div class="prj-banner" style="margin-top:1rem;"><b>Datos sintéticos.</b> La semilla reproducible '
            "demuestra el sistema; no sustituye mediciones reales ni constituye evidencia científica.</div>",
            unsafe_allow_html=True,
        )

    with right:
        with st.container(border=True):
            st.markdown("### Ingresar")
            st.caption("Use su cuenta institucional. Tras cinco intentos fallidos la cuenta se bloquea 15 minutos.")

            show_demo = os.environ.get("SHOW_DEMO_USERS", "true").lower() in ("1", "true", "yes")
            if show_demo:
                demo_password = os.environ.get("DEMO_PASSWORD", "Interop#2026")
                choice = st.selectbox(
                    "Cuenta de demostración",
                    options=[code for code, _ in DEMO_ROLES],
                    format_func=lambda code: f"{code} · {dict(DEMO_ROLES)[code]}",
                    index=None,
                    placeholder="Elegir una cuenta…",
                    key="demo_choice",
                )
                if choice and st.session_state.get("_demo_applied") != choice:
                    st.session_state["username"] = choice
                    st.session_state["password"] = demo_password
                    st.session_state["_demo_applied"] = choice

            with st.form("login", clear_on_submit=False):
                username = st.text_input("Usuario o correo", key="username", autocomplete="username")
                password = st.text_input("Contraseña", type="password", key="password", autocomplete="current-password")
                submitted = st.form_submit_button("Ingresar", use_container_width=True, type="primary")

            if submitted:
                if not username.strip() or not password:
                    st.warning("Escriba usuario y contraseña.")
                else:
                    try:
                        state.login(username, password)
                    except ApiError as exc:
                        detail = exc.detail if isinstance(exc.detail, str) else str(exc)
                        st.error(detail)
                        if exc.request_id:
                            st.caption(f"Identificador de la solicitud: {exc.request_id}")
                    except httpx.HTTPError:
                        st.error("No se pudo contactar la API. Verifique que el servicio esté en ejecución.")
                    else:
                        st.rerun()

            with st.expander("¿Olvidó su contraseña?"):
                st.caption("Indique el correo de la cuenta. Si está activa, se enviarán instrucciones.")
                with st.form("reset"):
                    email = st.text_input("Correo institucional", key="reset_email")
                    asked = st.form_submit_button("Solicitar recuperación")
                if asked:
                    try:
                        state.client().post("/api/auth/password-reset/request", {"email": email.strip()})
                        st.success("Si el correo corresponde a una cuenta activa, se enviaron instrucciones.")
                    except ApiError as exc:
                        st.error(str(exc))

    st.markdown(
        '<div style="margin-top:2rem;font-size:.72rem;color:#6f7d84;">Interop Ambiental · PRJ-15 · '
        "Python · Streamlit · FastAPI · PostgreSQL/PostGIS</div>",
        unsafe_allow_html=True,
    )
    _health()


def _health() -> None:
    base = state.client().base_url
    try:
        h = httpx.get(f"{base}/api/health", timeout=3).json()
        ready = httpx.get(f"{base}/api/health/ready", timeout=3).json()
    except Exception:
        st.markdown('<span class="prj-badge info">API sin conexión</span>', unsafe_allow_html=True)
        return
    checks = ready.get("checks", {})
    st.markdown(
        f'<span class="prj-badge real">API {h.get("version", "")} operativa</span> '
        f'<span style="font-size:.74rem;color:#6f7d84;">PostGIS {checks.get("postgis", "?")} · '
        f'migración {checks.get("migration", "?")}</span>',
        unsafe_allow_html=True,
    )
