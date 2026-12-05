"""Administración de usuarios y roles (M01)."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Permission, Role, User
from app.rbac import ALL_CODES
from app.services.audit import diff
from app.services.auth import set_password


class UserRuleError(Exception):
    pass


def _snapshot(u: User) -> dict:
    return {"email": u.email, "full_name": u.full_name, "role": u.role.code, "is_active": u.is_active}


def get_role(db: Session, code: str) -> Role:
    role = db.execute(select(Role).where(Role.code == code)).scalar_one_or_none()
    if role is None:
        raise UserRuleError(f"Rol desconocido: {code}")
    return role


def _active_admins(db: Session) -> int:
    return db.execute(select(func.count()).select_from(User).join(Role).where(Role.code == "admin", User.is_active.is_(True))).scalar_one()


def create_user(db: Session, *, username: str, email: str, full_name: str, role: str, password: str, must_change: bool) -> User:
    email = email.lower()
    if db.execute(select(User.id).where((func.lower(User.username) == username) | (func.lower(User.email) == email))).first():
        raise UserRuleError("El usuario o correo ya existe")
    user = User(username=username, email=email, full_name=full_name, role=get_role(db, role), password_hash="!")
    set_password(db, user, password, must_change=must_change)
    db.add(user)
    db.flush()
    return user


def update_user(db: Session, user: User, actor: User, changes: dict) -> dict:
    before = _snapshot(user)
    if "email" in changes and changes["email"] is not None:
        email = changes["email"].lower()
        clash = db.execute(select(User.id).where(func.lower(User.email) == email, User.id != user.id)).first()
        if clash:
            raise UserRuleError("El correo ya está en uso")
        user.email = email
    if changes.get("full_name") is not None:
        user.full_name = changes["full_name"]
    demoting = changes.get("role") is not None and changes["role"] != user.role.code and user.role.code == "admin"
    deactivating = changes.get("is_active") is False and user.is_active
    if (demoting or deactivating) and user.role.code == "admin" and _active_admins(db) <= 1:
        raise UserRuleError("No se puede dejar el sistema sin administradores activos")
    if deactivating and user.id == actor.id:
        raise UserRuleError("No puede desactivar su propia cuenta")
    if changes.get("role") is not None:
        user.role = get_role(db, changes["role"])
    if changes.get("is_active") is not None:
        user.is_active = changes["is_active"]
    db.flush()
    return diff(before, _snapshot(user))


def admin_reset_password(db: Session, user: User, temporary_password: str) -> None:
    set_password(db, user, temporary_password, must_change=True)


def unlock(user: User) -> None:
    user.failed_logins = 0
    user.locked_until = None


def set_role_permissions(db: Session, role: Role, codes: list[str]) -> dict:
    unknown = set(codes) - ALL_CODES
    if unknown:
        raise UserRuleError(f"Permisos desconocidos: {sorted(unknown)}")
    if role.code == "admin" and not {"users:manage", "roles:manage"} <= set(codes):
        raise UserRuleError("El rol admin debe conservar users:manage y roles:manage")
    before = sorted(role.permission_codes)
    role.permissions = list(db.execute(select(Permission).where(Permission.code.in_(codes))).scalars())
    db.flush()
    after = sorted(role.permission_codes)
    return {"added": sorted(set(after) - set(before)), "removed": sorted(set(before) - set(after))}
