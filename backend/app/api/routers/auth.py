from typing import Annotated

from fastapi import APIRouter, HTTPException, Request, Response, status

from app.api.deps import Authenticated, DbSession, audited
from app.core.config import get_settings
from app.core.security import create_access_token
from app.schemas.auth import (
    ChangePasswordIn,
    LoginIn,
    MeOut,
    PasswordResetConfirmIn,
    PasswordResetRequestIn,
    TokenOut,
)
from app.services import auth as auth_svc
from app.services.audit import AuditInfo

router = APIRouter(prefix="/auth", tags=["M01 · Autenticación"])

GENERIC_LOGIN_ERROR = "Credenciales inválidas o cuenta bloqueada temporalmente"


def _set_refresh_cookie(response: Response, token: str) -> None:
    s = get_settings()
    response.set_cookie(
        s.refresh_cookie_name,
        token,
        max_age=s.refresh_token_days * 86400,
        httponly=True,
        secure=s.refresh_cookie_secure,
        samesite="strict",
        path="/api/auth",
    )


def _clear_refresh_cookie(response: Response) -> None:
    s = get_settings()
    response.delete_cookie(s.refresh_cookie_name, path="/api/auth", samesite="strict", httponly=True)


def _issue(response: Response, issued: auth_svc.IssuedSession) -> TokenOut:
    token, expires = create_access_token(user_id=issued.user.id, role=issued.user.role.code, session_id=issued.session.id)
    _set_refresh_cookie(response, issued.refresh_token)
    return TokenOut(access_token=token, expires_in=expires)


def _fill_user(info: AuditInfo, user) -> None:
    if user is not None:
        info.user_id, info.username, info.role = user.id, user.username, user.role.code


@router.post("/login", response_model=TokenOut, summary="Iniciar sesión")
def login(
    audit: Annotated[AuditInfo, audited("M01", "auth.login", "user")], body: LoginIn, request: Request, response: Response, db: DbSession
) -> TokenOut:
    ip = request.client.host if request.client else None
    try:
        issued = auth_svc.login(db, body.username, body.password, ip, request.headers.get("user-agent"))
    except auth_svc.AuthError as e:
        _fill_user(audit, e.user)
        audit.username = audit.username or body.username[:64]
        audit.outcome = "denied"
        audit.note = f"motivo={e.reason}"
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, GENERIC_LOGIN_ERROR) from None
    _fill_user(audit, issued.user)
    audit.resource_id = str(issued.user.id)
    audit.note = f"sesion={issued.session.id}"
    return _issue(response, issued)


@router.post("/refresh", response_model=TokenOut, summary="Renovar token de acceso (rota el refresh)")
def refresh(
    audit: Annotated[AuditInfo, audited("M01", "auth.refresh", "session")], request: Request, response: Response, db: DbSession
) -> TokenOut:
    token = request.cookies.get(get_settings().refresh_cookie_name)
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sin sesión")
    try:
        issued = auth_svc.refresh(db, token)
    except auth_svc.AuthError as e:
        audit.outcome, audit.note = "denied", f"motivo={e.reason}"
        _clear_refresh_cookie(response)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sesión expirada") from None
    _fill_user(audit, issued.user)
    audit.resource_id = str(issued.session.id)
    return _issue(response, issued)


@router.post("/logout", status_code=204, summary="Cerrar sesión")
def logout(
    audit: Annotated[AuditInfo, audited("M01", "auth.logout", "session")], current: Authenticated, response: Response, db: DbSession
) -> Response:
    auth_svc.revoke_session(db, current.session_id, "logout")
    db.commit()
    audit.resource_id = str(current.session_id)
    _clear_refresh_cookie(response)
    response.status_code = 204
    return response


@router.get("/me", response_model=MeOut, summary="Usuario actual y permisos")
def me(current: Authenticated) -> MeOut:
    u = current.user
    return MeOut(
        id=u.id,
        username=u.username,
        email=u.email,
        full_name=u.full_name,
        role=u.role,
        permissions=sorted(current.permissions),
        must_change_password=u.must_change_password,
        last_login_at=u.last_login_at,
    )


@router.post("/change-password", status_code=204, summary="Cambiar la propia contraseña")
def change_password(
    audit: Annotated[AuditInfo, audited("M01", "auth.change_password", "user")],
    body: ChangePasswordIn,
    current: Authenticated,
    db: DbSession,
) -> Response:
    audit.resource_id = str(current.user.id)
    try:
        auth_svc.change_password(db, current.user, body.current_password, body.new_password, current.session_id)
    except auth_svc.AuthError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "La contraseña actual no es correcta") from None
    except auth_svc.PasswordPolicyError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, e.errors) from None
    return Response(status_code=204)


@router.post("/password-reset/request", status_code=202, summary="Solicitar recuperación de contraseña")
def password_reset_request(
    audit: Annotated[AuditInfo, audited("M01", "auth.reset_request", "user")], body: PasswordResetRequestIn, db: DbSession
) -> dict:
    prt = auth_svc.request_password_reset(db, body.email)
    audit.note = "token_emitido" if prt else "sin_usuario_activo"
    if prt:
        audit.resource_id = str(prt.user_id)
    return {"detail": "Si el correo corresponde a una cuenta activa, se enviaron instrucciones."}


@router.post("/password-reset/confirm", status_code=204, summary="Confirmar recuperación con token")
def password_reset_confirm(
    audit: Annotated[AuditInfo, audited("M01", "auth.reset_confirm", "user")], body: PasswordResetConfirmIn, db: DbSession
) -> Response:
    try:
        user = auth_svc.confirm_password_reset(db, body.token, body.new_password)
    except auth_svc.AuthError as e:
        audit.note = f"motivo={e.reason}"
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Enlace inválido o vencido") from None
    except auth_svc.PasswordPolicyError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, e.errors) from None
    _fill_user(audit, user)
    audit.resource_id = str(user.id)
    return Response(status_code=204)
