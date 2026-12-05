# M01 · Cuenta: datos del usuario, permisos efectivos y cambio de contraseña.
from __future__ import annotations

import httpx
import streamlit as st

from core import state, ui
from views import fail


def render() -> None:
    user = state.me() or {}
    api = state.client()
    forced = state.must_change_password()

    ui.page_header(
        "M01 · Cuenta",
        "Cambio de contraseña obligatorio" if forced else "Mi cuenta",
        "La contraseña temporal debe reemplazarse antes de operar. El cambio revoca las demás sesiones abiertas."
        if forced
        else "Datos de la sesión, permisos efectivos y cambio de contraseña.",
    )
    if forced:
        st.warning("Su cuenta tiene una contraseña temporal. Cambie la contraseña para continuar.")

    c1, c2 = st.columns([1.2, 1], gap="large")
    with c1:
        st.markdown(
            f'<div class="prj-card"><div class="prj-user"><div class="n">{user.get("full_name", "")}</div>'
            f'<div class="r">{user.get("role", {}).get("name", "")}</div></div>'
            f'<p style="font-size:.86rem;margin:.7rem 0 .2rem 0;"><b>Usuario.</b> {user.get("username", "")}</p>'
            f'<p style="font-size:.86rem;margin:.2rem 0;"><b>Correo.</b> {user.get("email", "")}</p>'
            f'<p style="font-size:.86rem;margin:.2rem 0;"><b>Último ingreso.</b> {(user.get("last_login_at") or "—")[:19].replace("T", " ")} UTC</p>'
            f'<p style="font-size:.86rem;margin:.2rem 0;"><b>Permisos efectivos.</b> {len(user.get("permissions") or [])}</p></div>',
            unsafe_allow_html=True,
        )
        with st.expander("Ver permisos efectivos"):
            st.write("\n".join(f"· `{p}`" for p in user.get("permissions") or []))

        st.divider()
        ui.section("Cambiar contraseña", "Mínimo 10 caracteres, con al menos una letra y un dígito.")
        with st.form("change-password"):
            current = st.text_input("Contraseña actual", type="password")
            new = st.text_input("Nueva contraseña", type="password")
            confirm = st.text_input("Repetir nueva contraseña", type="password")
            if st.form_submit_button("Cambiar contraseña", type="primary"):
                if new != confirm:
                    st.error("La confirmación no coincide.")
                elif not new:
                    st.warning("Escriba la nueva contraseña.")
                else:
                    try:
                        api.post("/api/auth/change-password", {"current_password": current, "new_password": new})
                    except Exception as exc:  # noqa: BLE001
                        fail(exc)
                    else:
                        if forced:
                            st.session_state["me"] = api.get("/api/auth/me")
                        ui.flash("Contraseña actualizada. Las demás sesiones fueron revocadas.")

    with c2:
        ui.section("Sesión")
        st.markdown(
            f'<div class="prj-note">API: <code>{api.base_url}</code><br>'
            f'Rol: <b>{user.get("role", {}).get("name", "")}</b> · tablero <code>{user.get("role", {}).get("dashboard", "")}</code></div>',
            unsafe_allow_html=True,
        )
        try:
            health = httpx.get(f"{api.base_url}/api/health/ready", timeout=3).json()
            checks = health.get("checks", {})
            ui.status(health.get("status") == "ready", f"Base de datos {checks.get('database', '?')} · PostGIS {checks.get('postgis', '?')} · migración {checks.get('migration', '?')}")
        except Exception:
            ui.status(False, "No se pudo consultar el estado de la API.")

        if st.button("Cerrar sesión", use_container_width=True):
            state.logout()
            st.rerun()

        st.caption("La sesión expira a los 15 minutos de inactividad del token; el refresh se renueva con cada uso.")
