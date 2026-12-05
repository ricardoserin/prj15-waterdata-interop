"""Autenticación: login con bloqueo, sesiones con refresh rotativo, recuperación y cambio de contraseña."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import (
    hash_password,
    new_opaque_token,
    password_needs_rehash,
    password_policy_errors,
    sha256_hex,
    verify_password,
)
from app.models import PasswordResetToken, User, UserSession
from app.services.email import send_email


class AuthError(Exception):
    def __init__(self, reason: str, user: User | None = None):
        super().__init__(reason)
        self.reason = reason
        self.user = user


class PasswordPolicyError(Exception):
    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


@dataclass
class IssuedSession:
    user: User
    session: UserSession
    refresh_token: str


def _now() -> datetime:
    return datetime.now(UTC)


def find_user(db: Session, login: str) -> User | None:
    login = login.strip().lower()
    return db.execute(select(User).where(or_(func.lower(User.username) == login, func.lower(User.email) == login))).scalar_one_or_none()


def _new_session(db: Session, user: User, ip: str | None, ua: str | None) -> tuple[UserSession, str]:
    token = new_opaque_token()
    sess = UserSession(
        user_id=user.id,
        refresh_hash=sha256_hex(token),
        expires_at=_now() + timedelta(days=get_settings().refresh_token_days),
        ip=ip,
        user_agent=(ua or "")[:256] or None,
    )
    db.add(sess)
    db.flush()
    return sess, token


def login(db: Session, login_name: str, password: str, ip: str | None, ua: str | None) -> IssuedSession:
    s = get_settings()
    user = find_user(db, login_name)
    password_ok = verify_password(password, user.password_hash if user else None)
    if user is None:
        raise AuthError("unknown_user")
    if user.locked_until and user.locked_until > _now():
        raise AuthError("locked", user)
    if not user.is_active:
        raise AuthError("inactive", user)
    if not password_ok:
        user.failed_logins += 1
        if user.failed_logins >= s.max_failed_logins:
            user.locked_until = _now() + timedelta(minutes=s.lockout_minutes)
            user.failed_logins = 0
            db.commit()
            raise AuthError("locked_now", user)
        db.commit()
        raise AuthError("bad_password", user)

    user.failed_logins = 0
    user.locked_until = None
    user.last_login_at = _now()
    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    sess, token = _new_session(db, user, ip, ua)
    db.commit()
    return IssuedSession(user, sess, token)


def refresh(db: Session, refresh_token: str) -> IssuedSession:
    """Rota el refresh token. Si se presenta un token ya rotado, revoca la sesión (reutilización)."""
    token_hash = sha256_hex(refresh_token)
    sess = db.execute(select(UserSession).where(UserSession.refresh_hash == token_hash)).scalar_one_or_none()
    if sess is None:
        raise AuthError("invalid_refresh")
    if sess.revoke_reason == "rotated":
        # Un refresh ya rotado solo puede volver a presentarse si fue copiado: se cierran todas las sesiones.
        revoke_all(db, sess.user_id, reason="refresh_reuse")
        db.commit()
        raise AuthError("refresh_reuse", db.get(User, sess.user_id))
    if sess.revoked_at is not None or sess.expires_at <= _now():
        raise AuthError("expired_refresh")
    user = db.get(User, sess.user_id)
    if user is None or not user.is_active:
        raise AuthError("inactive")

    # Rotación: la sesión vigente se cierra (conserva su hash como marcador de reutilización) y se crea otra.
    sess.revoked_at = _now()
    sess.revoke_reason = "rotated"
    new_sess, new_token = _new_session(db, user, sess.ip, sess.user_agent)
    new_sess.last_used_at = _now()
    db.commit()
    return IssuedSession(user, new_sess, new_token)


def revoke_session(db: Session, session_id: uuid.UUID, reason: str = "logout") -> None:
    db.execute(
        update(UserSession)
        .where(UserSession.id == session_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=_now(), revoke_reason=reason)
    )


def revoke_all(db: Session, user_id: uuid.UUID, reason: str, except_session: uuid.UUID | None = None) -> int:
    stmt = update(UserSession).where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
    if except_session is not None:
        stmt = stmt.where(UserSession.id != except_session)
    return db.execute(stmt.values(revoked_at=_now(), revoke_reason=reason)).rowcount


def session_is_active(db: Session, session_id: uuid.UUID) -> bool:
    sess = db.get(UserSession, session_id)
    return sess is not None and sess.revoked_at is None and sess.expires_at > _now()


def set_password(db: Session, user: User, new_password: str, *, must_change: bool = False) -> None:
    errors = password_policy_errors(new_password)
    if errors:
        raise PasswordPolicyError(errors)
    user.password_hash = hash_password(new_password)
    user.password_changed_at = _now()
    user.must_change_password = must_change
    user.failed_logins = 0
    user.locked_until = None


def change_password(db: Session, user: User, current: str, new: str, current_session: uuid.UUID) -> None:
    if not verify_password(current, user.password_hash):
        raise AuthError("bad_password", user)
    if current == new:
        raise PasswordPolicyError(["La nueva contraseña debe ser distinta de la actual"])
    set_password(db, user, new)
    revoke_all(db, user.id, reason="password_changed", except_session=current_session)
    db.commit()


def request_password_reset(db: Session, email: str) -> PasswordResetToken | None:
    """Crea un token y envía el correo. Devuelve None si no hay usuario activo (la API responde igual)."""
    s = get_settings()
    user = find_user(db, email)
    if user is None or not user.is_active:
        return None
    token = new_opaque_token()
    prt = PasswordResetToken(user_id=user.id, token_hash=sha256_hex(token), expires_at=_now() + timedelta(minutes=s.password_reset_minutes))
    db.add(prt)
    link = f"{s.frontend_base_url.rstrip('/')}/restablecer?token={token}"
    send_email(
        db,
        to=user.email,
        subject="Recuperación de contraseña — Interop Ambiental",
        body=(
            f"Hola {user.full_name}:\n\nSe solicitó restablecer tu contraseña. El enlace vence en "
            f"{s.password_reset_minutes} minutos y solo puede usarse una vez:\n\n{link}\n\n"
            "Si no fuiste tú, ignora este mensaje."
        ),
    )
    db.commit()
    return prt


def confirm_password_reset(db: Session, token: str, new_password: str) -> User:
    prt = db.execute(select(PasswordResetToken).where(PasswordResetToken.token_hash == sha256_hex(token))).scalar_one_or_none()
    if prt is None or prt.used_at is not None or prt.expires_at <= _now():
        raise AuthError("invalid_reset_token")
    user = db.get(User, prt.user_id)
    if user is None or not user.is_active:
        raise AuthError("inactive")
    set_password(db, user, new_password)
    prt.used_at = _now()
    revoke_all(db, user.id, reason="password_reset")
    db.commit()
    return user
