# Estado de sesión: cliente API, usuario autenticado y registro de entrada/salida por módulo.
from __future__ import annotations

import time
import uuid

import streamlit as st

from core.api import Api, ApiError


def client() -> Api:
    if "api" not in st.session_state:
        st.session_state.api = Api()
    return st.session_state.api


def me() -> dict | None:
    return st.session_state.get("me")


def is_authenticated() -> bool:
    user = me()
    return bool(user and st.session_state.get("api") and st.session_state.api.token)


def can(permission: str) -> bool:
    user = me() or {}
    return permission in (user.get("permissions") or [])


def can_any(*permissions: str) -> bool:
    return any(can(p) for p in permissions)


def login(username: str, password: str) -> dict:
    api = client()
    api.login(username.strip(), password)
    user = api.get("/api/auth/me")
    st.session_state.me = user
    st.session_state.visit = None
    return user


def logout() -> None:
    record_exit()
    try:
        client().logout()
    finally:
        for key in ("me", "visit", "api"):
            st.session_state.pop(key, None)


def must_change_password() -> bool:
    return bool((me() or {}).get("must_change_password"))


# --------------------------------------------------------------------------- #
# Bitácora: entrada y salida por módulo (M12). Un evento por visita, con duración.
# --------------------------------------------------------------------------- #
def record_visit(module: str, page: str) -> None:
    current = st.session_state.get("visit")
    key = f"{module}:{page}"
    if current and current.get("key") == key:
        return
    if current:
        _send_visit(current, action="exit", duration_ms=int((time.time() - current["start"]) * 1000))
    visit = {"key": key, "id": uuid.uuid4().hex, "module": module, "page": page, "start": time.time()}
    st.session_state.visit = visit
    _send_visit(visit, action="enter", duration_ms=0)


def record_exit() -> None:
    current = st.session_state.get("visit")
    if current:
        _send_visit(current, action="exit", duration_ms=int((time.time() - current["start"]) * 1000))
        st.session_state.visit = None


def _send_visit(visit: dict, action: str, duration_ms: int) -> None:
    try:
        client().post(
            "/api/audit/visit",
            {
                "visit_id": visit["id"],
                "module": visit["module"],
                "page": visit["page"][:120],
                "action": action,
                "duration_ms": max(0, duration_ms),
            },
        )
    except (ApiError, Exception):  # la auditoría nunca debe romper la interfaz
        pass
