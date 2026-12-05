# M01 · Usuarios, roles y permisos.
from __future__ import annotations

import streamlit as st

from core import state, ui
from views import fail, page


@page("M01", "Usuarios y roles", "users:read")
def render() -> None:
    api = state.client()
    ui.page_header(
        "M01 · Seguridad",
        "Usuarios, roles y permisos",
        "El rol es un conjunto de permisos editables; la API valida cada permiso aunque la interfaz oculte la opción.",
    )
    try:
        users = api.get("/api/users", {"limit": 200})["items"]
        roles = api.get("/api/roles")
    except Exception as exc:  # noqa: BLE001
        fail(exc)
        return

    tabs = st.tabs(["Usuarios", "Roles y permisos"])
    with tabs[0]:
        _users(users, roles)
    with tabs[1]:
        _roles(roles)


def _users(users: list[dict], roles: list[dict]) -> None:
    active = sum(1 for u in users if u["is_active"])
    locked = sum(1 for u in users if u.get("locked_until"))
    pending = sum(1 for u in users if u["must_change_password"])
    ui.kpis(
        [
            {"label": "Cuentas", "value": ui.fmt_int(len(users)), "hint": f"{active} activas"},
            {"label": "Bloqueadas", "value": ui.fmt_int(locked), "hint": "por intentos fallidos", "tone": "norm" if locked else "ok"},
            {"label": "Cambio de contraseña pendiente", "value": ui.fmt_int(pending), "hint": "temporal asignada", "tone": "ochre" if pending else "ok"},
            {"label": "Roles definidos", "value": ui.fmt_int(len(roles)), "hint": "matriz editable"},
        ]
    )

    rows = [
        {
            "username": u["username"],
            "full_name": u["full_name"],
            "email": u["email"],
            "role": u["role"]["name"],
            "estado": "Bloqueada" if u.get("locked_until") else ("Activa" if u["is_active"] else "Inactiva"),
            "must_change": "sí" if u["must_change_password"] else "no",
            "locked": (u.get("locked_until") or "")[:16].replace("T", " ") or "—",
            "last_login": (u.get("last_login_at") or "")[:16].replace("T", " ") or "—",
        }
        for u in users
    ]
    ui.table(
        rows,
        [
            {"key": "username", "label": "Usuario", "kind": "text"},
            {"key": "full_name", "label": "Nombre", "kind": "text"},
            {"key": "role", "label": "Rol", "kind": "text"},
            {"key": "estado", "label": "Estado", "kind": "text"},
            {"key": "must_change", "label": "Debe cambiar clave", "kind": "text"},
            {"key": "last_login", "label": "Último ingreso", "kind": "text"},
        ],
        export_columns=[
            {"key": "username", "label": "Usuario", "kind": "text"},
            {"key": "full_name", "label": "Nombre", "kind": "text"},
            {"key": "email", "label": "Correo", "kind": "text"},
            {"key": "role", "label": "Rol", "kind": "text"},
            {"key": "estado", "label": "Estado", "kind": "text"},
            {"key": "must_change", "label": "Debe cambiar clave", "kind": "text"},
            {"key": "locked", "label": "Bloqueada hasta (UTC)", "kind": "text"},
            {"key": "last_login", "label": "Último ingreso (UTC)", "kind": "text"},
        ],
        number=1,
        title=f"Cuentas registradas ({len(users)})",
        source="Fuente: M01 · datos de cuenta; nunca se muestra el hash de la contraseña.",
        interpretation_data={
            "resumen": f"{len(users)} cuentas, {active} activas y {locked} bloqueadas por intentos fallidos.",
            "hallazgos": [
                f"{pending} cuentas tienen contraseña temporal y deben cambiarla antes de operar.",
                "Los permisos efectivos se calculan a partir del rol y se consultan en «Roles y permisos».",
            ],
            "significado": "Una cuenta inactiva o bloqueada no puede usar la API aunque conserve su token: la sesión se revoca al desactivarla.",
            "limitaciones": ["La tabla no muestra el historial de sesiones; eso se consulta en la bitácora (M12)."],
        },
        key="users-table",
    )

    if not state.can("users:manage"):
        ui.note("Su rol puede consultar usuarios, pero no crear, desactivar ni restablecer credenciales.")
        return

    st.divider()
    left, right = st.columns([1.15, 1], gap="large")
    with left:
        ui.section("Crear cuenta", "La contraseña temporal obliga al cambio en el primer ingreso.")
        with st.form("create-user"):
            username = st.text_input("Usuario", placeholder="nombre.apellido")
            full_name = st.text_input("Nombre completo")
            email = st.text_input("Correo")
            role = st.selectbox("Rol", [r["code"] for r in roles], format_func=lambda c: next(f"{c} · {r['name']}" for r in roles if r["code"] == c))
            password = st.text_input("Contraseña temporal", type="password")
            must_change = st.checkbox("Exigir cambio en el primer ingreso", value=True)
            if st.form_submit_button("Crear cuenta", type="primary"):
                try:
                    state.client().post(
                        "/api/users",
                        {
                            "username": username.strip(),
                            "full_name": full_name.strip(),
                            "email": email.strip(),
                            "role": role,
                            "password": password,
                            "must_change_password": must_change,
                        },
                    )
                except Exception as exc:  # noqa: BLE001
                    fail(exc)
                else:
                    ui.flash("Cuenta creada.")

    with right:
        ui.section("Administrar cuenta", "Cambios de rol, desactivación y credenciales.")
        target = st.selectbox("Cuenta", [u["username"] for u in users], key="user_pick")
        user = next((u for u in users if u["username"] == target), None)
        if user is None:
            ui.empty("No hay cuentas registradas para administrar.")
            return
        with st.form(f"edit-user-{user['id']}"):
            new_role = st.selectbox("Rol", [r["code"] for r in roles], index=[r["code"] for r in roles].index(user["role"]["code"]), format_func=lambda c: next(r["name"] for r in roles if r["code"] == c))
            if st.form_submit_button("Guardar rol"):
                try:
                    state.client().patch(f"/api/users/{user['id']}", {"role": new_role})
                except Exception as exc:  # noqa: BLE001
                    fail(exc)
                else:
                    ui.flash("Rol actualizado.")

        if user["is_active"]:
            if st.button("Desactivar cuenta", key=f"deact-{user['id']}", use_container_width=True):
                _confirm_deactivate(user)
        else:
            if st.button("Reactivar cuenta", key=f"react-{user['id']}", use_container_width=True):
                try:
                    state.client().patch(f"/api/users/{user['id']}", {"is_active": True})
                except Exception as exc:  # noqa: BLE001
                    fail(exc)
                else:
                    ui.flash("Cuenta reactivada.")

        with st.expander("Restablecer contraseña"):
            temp = st.text_input("Nueva contraseña temporal", type="password", key=f"temp-{user['id']}")
            if st.button("Asignar contraseña temporal", key=f"reset-{user['id']}", use_container_width=True):
                if len(temp) < 10:
                    st.warning("La contraseña temporal debe tener al menos 10 caracteres.")
                else:
                    _confirm_reset(user, temp)
        if user.get("locked_until"):
            if st.button("Desbloquear cuenta", use_container_width=True):
                try:
                    state.client().post(f"/api/users/{user['id']}/unlock")
                except Exception as exc:  # noqa: BLE001
                    fail(exc)
                else:
                    ui.flash("Cuenta desbloqueada.")


@st.dialog("Desactivar cuenta")
def _confirm_deactivate(user: dict) -> None:
    st.write(f"¿Desactivar la cuenta **{user['username']}**?")
    st.caption("Se revocarán sus sesiones abiertas y no podrá ingresar hasta que la reactive.")
    if st.button("Sí, desactivar", type="primary", use_container_width=True):
        try:
            state.client().patch(f"/api/users/{user['id']}", {"is_active": False})
        except Exception as exc:  # noqa: BLE001
            fail(exc)
        else:
            ui.flash("Cuenta desactivada; sus sesiones fueron revocadas.")
    if st.button("Cancelar", use_container_width=True):
        st.rerun()


@st.dialog("Restablecer contraseña")
def _confirm_reset(user: dict, temp_password: str) -> None:
    st.write(f"Se asignará una contraseña temporal a **{user['username']}** y se cerrarán sus sesiones abiertas.")
    st.caption("La persona deberá cambiarla en su siguiente ingreso.")
    if st.button("Sí, asignar", type="primary", use_container_width=True):
        try:
            state.client().post(f"/api/users/{user['id']}/reset-password", {"temporary_password": temp_password})
        except Exception as exc:  # noqa: BLE001
            fail(exc)
        else:
            ui.flash("Contraseña temporal asignada; las sesiones abiertas se revocaron.")
    if st.button("Cancelar", use_container_width=True):
        st.rerun()


def _roles(roles: list[dict]) -> None:
    rows = [
        {
            "code": r["code"],
            "name": r["name"],
            "dashboard": r["dashboard"],
            "n": len(r["permissions"]),
            "description": r["description"],
        }
        for r in roles
    ]
    ui.table(
        rows,
        [
            {"key": "code", "label": "Código", "kind": "text"},
            {"key": "name", "label": "Rol", "kind": "text"},
            {"key": "dashboard", "label": "Tablero", "kind": "text"},
            {"key": "n", "label": "Permisos", "kind": "integer"},
            {"key": "description", "label": "Alcance", "kind": "text"},
        ],
        number=2,
        title="Roles y número de permisos",
        source="Fuente: M01 · la asignación por defecto se carga con la semilla y es editable.",
        interpretation_data={
            "resumen": f"El sistema define {len(roles)} roles con distinto alcance; el administrador concentra todos los permisos.",
            "hallazgos": ["El rol Auditor no tiene permisos de escritura.", "Los permisos futuros (EDA, IA, reportes) ya están declarados para que la matriz sea estable."],
            "significado": "Separar lectura, operación y auditoría reduce el riesgo de que un usuario altere lo que luego debe fiscalizar.",
            "limitaciones": ["Un rol con demasiados permisos pierde el principio de mínimo privilegio: revíselo antes de producción."],
        },
        key="roles-table",
    )

    ui.section("Permisos del rol", "Marque los permisos que debe tener el rol seleccionado.")
    all_perms = sorted({p["code"] for r in roles for p in r["permissions"]})
    role_code = st.selectbox("Rol", [r["code"] for r in roles], format_func=lambda c: next(f"{c} · {r['name']}" for r in roles if r["code"] == c), key="role_pick")
    role = next(r for r in roles if r["code"] == role_code)
    current = sorted(p["code"] for p in role["permissions"])
    with st.form(f"perms-{role_code}"):
        chosen = st.multiselect("Permisos", all_perms, default=current, help="Formato recurso:acción")
        if st.form_submit_button("Aplicar permisos", type="primary", disabled=not state.can("roles:manage")):
            try:
                state.client().put(f"/api/roles/{role_code}/permissions", {"permissions": chosen})
            except Exception as exc:  # noqa: BLE001
                fail(exc)
            else:
                ui.flash("Permisos actualizados. El cambio queda en la bitácora y aplica al siguiente inicio de sesión.")
    if not state.can("roles:manage"):
        st.caption("Solo el Administrador puede modificar la matriz de permisos.")
