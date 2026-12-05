import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response, status
from sqlalchemy import func, or_, select

from app.api.deps import CurrentUser, DbSession, audited, require
from app.models import Role, User
from app.schemas.auth import AdminPasswordReset, RoleOut, RolePermissionsUpdate, UserCreate, UserOut, UserUpdate
from app.schemas.common import Page
from app.services import auth as auth_svc
from app.services import users as users_svc
from app.services.audit import AuditInfo

router = APIRouter(tags=["M01 · Usuarios y roles"])


def _get_user(db, user_id: uuid.UUID) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Usuario no encontrado")
    return user


@router.get("/users", response_model=Page[UserOut], summary="Listar usuarios")
def list_users(
    audit: Annotated[AuditInfo, audited("M01", "user.list", "user", force=True)],
    _: Annotated[CurrentUser, require("users:read")],
    db: DbSession,
    q: str | None = Query(default=None, max_length=100),
    role: str | None = None,
    active: bool | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> Page[UserOut]:
    stmt = select(User).join(Role)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(
            or_(func.lower(User.username).like(like), func.lower(User.email).like(like), func.lower(User.full_name).like(like))
        )
    if role:
        stmt = stmt.where(Role.code == role)
    if active is not None:
        stmt = stmt.where(User.is_active.is_(active))
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(stmt.order_by(User.username).limit(limit).offset(offset)).scalars().all()
    return Page(items=[UserOut.model_validate(u) for u in rows], total=total, limit=limit, offset=offset)


@router.post("/users", response_model=UserOut, status_code=201, summary="Crear usuario")
def create_user(
    audit: Annotated[AuditInfo, audited("M01", "user.create", "user")],
    _: Annotated[CurrentUser, require("users:manage")],
    body: UserCreate,
    db: DbSession,
) -> UserOut:
    try:
        user = users_svc.create_user(
            db,
            username=body.username,
            email=body.email,
            full_name=body.full_name,
            role=body.role,
            password=body.password,
            must_change=body.must_change_password,
        )
    except users_svc.UserRuleError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from None
    except auth_svc.PasswordPolicyError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, e.errors) from None
    db.commit()
    audit.resource_id = str(user.id)
    audit.changes = {"username": user.username, "email": user.email, "role": user.role.code}
    return UserOut.model_validate(user)


@router.patch("/users/{user_id}", response_model=UserOut, summary="Editar usuario")
def update_user(
    audit: Annotated[AuditInfo, audited("M01", "user.update", "user")],
    current: Annotated[CurrentUser, require("users:manage")],
    user_id: uuid.UUID,
    body: UserUpdate,
    db: DbSession,
) -> UserOut:
    user = _get_user(db, user_id)
    audit.resource_id = str(user.id)
    try:
        changes = users_svc.update_user(db, user, current.user, body.model_dump(exclude_unset=True))
    except users_svc.UserRuleError as e:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from None
    if body.is_active is False:
        auth_svc.revoke_all(db, user.id, reason="deactivated")
    db.commit()
    audit.changes = changes
    return UserOut.model_validate(user)


@router.post("/users/{user_id}/reset-password", status_code=204, summary="Asignar contraseña temporal")
def admin_reset_password(
    audit: Annotated[AuditInfo, audited("M01", "user.reset_password", "user")],
    _: Annotated[CurrentUser, require("users:manage")],
    user_id: uuid.UUID,
    body: AdminPasswordReset,
    db: DbSession,
) -> Response:
    user = _get_user(db, user_id)
    audit.resource_id = str(user.id)
    try:
        users_svc.admin_reset_password(db, user, body.temporary_password)
    except auth_svc.PasswordPolicyError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, e.errors) from None
    auth_svc.revoke_all(db, user.id, reason="admin_reset")
    db.commit()
    audit.changes = {"must_change_password": True}
    return Response(status_code=204)


@router.post("/users/{user_id}/unlock", status_code=204, summary="Desbloquear cuenta")
def unlock_user(
    audit: Annotated[AuditInfo, audited("M01", "user.unlock", "user")],
    _: Annotated[CurrentUser, require("users:manage")],
    user_id: uuid.UUID,
    db: DbSession,
) -> Response:
    user = _get_user(db, user_id)
    audit.resource_id = str(user.id)
    users_svc.unlock(user)
    db.commit()
    return Response(status_code=204)


@router.get("/roles", response_model=list[RoleOut], summary="Roles y permisos")
def list_roles(_: Annotated[CurrentUser, require("roles:read", "users:read", any_of=True)], db: DbSession) -> list[RoleOut]:
    roles = db.execute(select(Role).order_by(Role.id)).scalars().all()
    return [RoleOut.model_validate(r) for r in roles]


@router.put("/roles/{code}/permissions", response_model=RoleOut, summary="Reemplazar permisos de un rol")
def set_role_permissions(
    audit: Annotated[AuditInfo, audited("M01", "role.set_permissions", "role")],
    _: Annotated[CurrentUser, require("roles:manage")],
    code: str,
    body: RolePermissionsUpdate,
    db: DbSession,
) -> RoleOut:
    role = db.execute(select(Role).where(Role.code == code)).scalar_one_or_none()
    if role is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Rol no encontrado")
    audit.resource_id = code
    try:
        audit.changes = users_svc.set_role_permissions(db, role, body.permissions)
    except users_svc.UserRuleError as e:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from None
    db.commit()
    return RoleOut.model_validate(role)
