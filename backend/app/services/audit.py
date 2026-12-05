"""Bitácora de auditoría (M12): escritura con cadena de hash y verificación de integridad."""

import hashlib
import json
import logging
import re
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models import AuditEvent

log = logging.getLogger(__name__)

GENESIS_HASH = "0" * 64
AUDIT_LOCK_KEY = 815_015_001  # clave arbitraria para pg_advisory_xact_lock
_SECRET_KEY = re.compile(r"pass|secret|token|hash|authorization|cookie|api[_-]?key", re.I)

HASHED_FIELDS = (
    "event_id",
    "started_at",
    "finished_at",
    "duration_ms",
    "user_id",
    "username",
    "role",
    "module",
    "operation",
    "outcome",
    "status_code",
    "http_method",
    "path",
    "resource_type",
    "resource_id",
    "request_id",
    "correlation_id",
    "ip",
    "user_agent",
    "changes",
    "error",
    "note",
)


@dataclass
class AuditInfo:
    """Contexto de auditoría que el middleware crea por solicitud y los endpoints completan."""

    module: str | None = None
    operation: str | None = None
    resource_type: str | None = None
    resource_id: str | None = None
    changes: dict[str, Any] | None = None
    note: str | None = None
    force: bool = False
    outcome: str | None = None
    user_id: uuid.UUID | None = None
    username: str | None = None
    role: str | None = None
    extra_error: dict[str, Any] | None = None
    tags: list[str] = field(default_factory=list)


def redact(value: Any) -> Any:
    """Reemplaza valores de claves sensibles por '***' de forma recursiva."""
    if isinstance(value, dict):
        return {k: ("***" if _SECRET_KEY.search(str(k)) else redact(v)) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v) for v in value]
    return value


def diff(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    """Diferencias campo a campo {campo: {"old": x, "new": y}} sin secretos."""
    out: dict[str, Any] = {}
    for key in sorted(set(before) | set(after)):
        if before.get(key) != after.get(key):
            out[key] = {"old": before.get(key), "new": after.get(key)}
    return redact(_jsonable(out))


def _jsonable(value: Any) -> Any:
    return json.loads(json.dumps(value, default=str, ensure_ascii=False))


def _norm(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat(timespec="microseconds")
    if isinstance(value, uuid.UUID):
        return str(value)
    return value


def compute_hash(prev_hash: str, fields: dict[str, Any]) -> str:
    payload = {k: _norm(fields.get(k)) for k in HASHED_FIELDS}
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
    return hashlib.sha256((prev_hash + canonical).encode("utf-8")).hexdigest()


def write_event(db: Session, **fields: Any) -> AuditEvent:
    """Inserta un evento encadenado. Debe usarse con una sesión dedicada que se confirma al salir.

    El lock consultivo serializa las inserciones para que el orden por id coincida con la cadena.
    """
    fields.setdefault("event_id", uuid.uuid4())
    for key in ("changes", "error"):
        if fields.get(key) is not None:
            fields[key] = redact(_jsonable(fields[key]))
    for key in ("path", "user_agent"):
        if fields.get(key):
            fields[key] = str(fields[key])[: 300 if key == "path" else 256]

    db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": AUDIT_LOCK_KEY})
    prev = db.execute(select(AuditEvent.hash).order_by(AuditEvent.id.desc()).limit(1)).scalar()
    prev_hash = prev or GENESIS_HASH
    event = AuditEvent(**fields, prev_hash=prev_hash, hash=compute_hash(prev_hash, fields))
    db.add(event)
    db.flush()
    return event


def record(session_factory, **fields: Any) -> None:
    """Escribe un evento en su propia transacción. Nunca propaga errores al flujo de negocio."""
    try:
        with session_factory() as db, db.begin():
            write_event(db, **fields)
    except Exception:  # noqa: BLE001 — la auditoría no debe tumbar la solicitud, pero sí quedar en logs
        log.exception("No se pudo escribir el evento de auditoría", extra={"path": fields.get("path")})


@dataclass
class VerificationResult:
    ok: bool
    checked: int
    anchor_hash: str
    anchored_at_genesis: bool
    first_broken_id: int | None
    detail: str


def iter_events(db: Session, batch: int = 2000) -> Iterator[AuditEvent]:
    last_id = 0
    while True:
        rows = db.execute(select(AuditEvent).where(AuditEvent.id > last_id).order_by(AuditEvent.id).limit(batch)).scalars().all()
        if not rows:
            return
        yield from rows
        last_id = rows[-1].id


def verify_chain(db: Session) -> VerificationResult:
    expected_prev: str | None = None
    anchor = GENESIS_HASH
    checked = 0
    for ev in iter_events(db):
        if expected_prev is None:
            anchor = ev.prev_hash
        elif ev.prev_hash != expected_prev:
            return VerificationResult(
                False, checked, anchor, anchor == GENESIS_HASH, ev.id, "Enlace roto: prev_hash no coincide con el hash anterior"
            )
        fields = {k: getattr(ev, k) for k in HASHED_FIELDS}
        if compute_hash(ev.prev_hash, fields) != ev.hash:
            return VerificationResult(
                False, checked, anchor, anchor == GENESIS_HASH, ev.id, "Contenido alterado: el hash recalculado no coincide"
            )
        expected_prev = ev.hash
        checked += 1
    detail = "Cadena íntegra" if checked else "Bitácora vacía"
    if checked and anchor != GENESIS_HASH:
        detail += " desde un ancla posterior a una depuración por retención"
    return VerificationResult(True, checked, anchor, anchor == GENESIS_HASH, None, detail)
