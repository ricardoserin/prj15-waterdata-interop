"""Dependencias de FastAPI: usuario autenticado, permisos y contexto de auditoría."""

import uuid
from dataclasses import dataclass
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.security import decode_access_token
from app.db.session import get_db
from app.models import User
from app.services.audit import AuditInfo
from app.services.auth import session_is_active

bearer = HTTPBearer(auto_error=False)

DbSession = Annotated[Session, Depends(get_db)]


@dataclass
class CurrentUser:
    user: User
    session_id: uuid.UUID
    permissions: frozenset[str]

    @property
    def role(self) -> str:
        return self.user.role.code

    def has(self, perm: str) -> bool:
        return perm in self.permissions


def audit_info(request: Request) -> AuditInfo:
    info = getattr(request.state, "audit", None)
    if info is None:  # fuera del middleware (p. ej. pruebas unitarias de dependencias)
        info = AuditInfo()
        request.state.audit = info
    return info


def audited(module: str, operation: str, resource_type: str | None = None, *, force: bool = False):
    """Declara módulo y operación de un endpoint para la bitácora. Debe ir antes de la autenticación."""

    def _dep(request: Request) -> AuditInfo:
        info = audit_info(request)
        info.module, info.operation = module, operation
        info.resource_type = resource_type or info.resource_type
        info.force = info.force or force
        return info

    return Depends(_dep)


def get_current_user(
    request: Request,
    db: DbSession,
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> CurrentUser:
    unauthorized = HTTPException(status.HTTP_401_UNAUTHORIZED, "No autenticado o sesión expirada", headers={"WWW-Authenticate": "Bearer"})
    if creds is None or creds.scheme.lower() != "bearer":
        raise unauthorized
    try:
        payload = decode_access_token(creds.credentials)
        user_id = uuid.UUID(payload["sub"])
        session_id = uuid.UUID(payload["sid"])
    except (jwt.PyJWTError, ValueError, KeyError):
        raise unauthorized from None
    user = db.get(User, user_id)
    if user is None or not user.is_active or not session_is_active(db, session_id):
        raise unauthorized
    info = audit_info(request)
    info.user_id, info.username, info.role = user.id, user.username, user.role.code
    return CurrentUser(user=user, session_id=session_id, permissions=frozenset(user.role.permission_codes))


Authenticated = Annotated[CurrentUser, Depends(get_current_user)]


def require(*perms: str, any_of: bool = False):
    """Exige todos los permisos indicados (o al menos uno si any_of=True)."""

    def _dep(current: Authenticated) -> CurrentUser:
        granted = [p in current.permissions for p in perms]
        if (any_of and not any(granted)) or (not any_of and not all(granted)):
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Permiso requerido: {', '.join(perms)}")
        if current.user.must_change_password:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Debe cambiar su contraseña antes de continuar")
        return current

    return Depends(_dep)
