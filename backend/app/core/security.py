"""Hash de contraseñas (Argon2id), tokens JWT de acceso y tokens opacos."""

import hashlib
import re
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import get_settings

_hasher = PasswordHasher()  # parámetros por defecto de argon2-cffi: Argon2id, t=3, m=64 MiB, p=4

# Hash calculado una vez para igualar tiempos cuando el usuario no existe.
_DUMMY_HASH = _hasher.hash("timing-equalizer-not-a-real-password")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def password_needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


def password_policy_errors(password: str) -> list[str]:
    s = get_settings()
    errors: list[str] = []
    if len(password) < s.password_min_length:
        errors.append(f"Debe tener al menos {s.password_min_length} caracteres")
    if not re.search(r"[A-Za-zÁÉÍÓÚáéíóúÑñ]", password):
        errors.append("Debe incluir al menos una letra")
    if not re.search(r"\d", password):
        errors.append("Debe incluir al menos un dígito")
    if password.lower() in {"password123", "contraseña1", "1234567890", "qwerty12345"}:
        errors.append("Contraseña demasiado común")
    return errors


def create_access_token(*, user_id: uuid.UUID, role: str, session_id: uuid.UUID) -> tuple[str, int]:
    s = get_settings()
    now = datetime.now(UTC)
    expires = now + timedelta(minutes=s.access_token_minutes)
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "role": role,
        "sid": str(session_id),
        "jti": secrets.token_hex(8),
        "iat": int(now.timestamp()),
        "exp": int(expires.timestamp()),
        "typ": "access",
    }
    token = jwt.encode(payload, s.jwt_secret, algorithm=s.jwt_algorithm)
    return token, s.access_token_minutes * 60


def decode_access_token(token: str) -> dict[str, Any]:
    s = get_settings()
    payload = jwt.decode(
        token,
        s.jwt_secret,
        algorithms=[s.jwt_algorithm],
        options={"require": ["exp", "sub", "sid", "typ"]},
    )
    if payload.get("typ") != "access":
        raise jwt.InvalidTokenError("Tipo de token inválido")
    return payload


def new_opaque_token() -> str:
    """Token aleatorio de 256 bits para refresh y recuperación de contraseña."""
    return secrets.token_urlsafe(32)


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()
