# Registro de páginas: permiso, módulo de bitácora y guardas comunes.
from __future__ import annotations

from collections.abc import Callable
from functools import wraps

import streamlit as st

from core import state, ui
from core.api import ApiError


def page(module: str, title: str, permission: str | None = None, any_of: tuple[str, ...] = ()) -> Callable:
    def decorator(fn: Callable) -> Callable:
        @wraps(fn)
        def wrapper() -> None:
            allowed = (not permission and not any_of) or (permission and state.can(permission)) or (any_of and state.can_any(*any_of))
            if not allowed:
                ui.page_header(module, title)
                st.error("Su rol no tiene permiso para este módulo. El intento quedó registrado en la bitácora.")
                return
            state.record_visit(module, title)
            fn()

        wrapper._prj_title = title  # type: ignore[attr-defined]
        wrapper._prj_module = module  # type: ignore[attr-defined]
        return wrapper

    return decorator


def fail(exc: Exception) -> None:
    if isinstance(exc, ApiError):
        if exc.status == 401:
            state.logout()
            st.session_state["flash"] = "La sesión expiró. Ingrese nuevamente."
            st.rerun()
            return
        detail = exc.detail if isinstance(exc.detail, str) else str(exc)
        rid = f" · solicitud `{exc.request_id}`" if exc.request_id else ""
        if exc.status == 403:
            st.warning(f"{detail} Su rol no autoriza esta operación; el intento quedó registrado.{rid}")
        else:
            st.error(f"{detail} (HTTP {exc.status}){rid}")
    else:
        st.error(f"Error inesperado: {exc}")


def money(value: float | None) -> str:
    return "—" if value is None else f"{value:,.0f}"
