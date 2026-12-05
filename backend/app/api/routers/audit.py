import csv
import io
import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select

from app.api.deps import Authenticated, CurrentUser, DbSession, audit_info, audited, require
from app.models import AuditEvent
from app.schemas.common import ORM, Page
from app.services.audit import AuditInfo, verify_chain

router = APIRouter(prefix="/audit", tags=["M12 · Bitácora y auditoría"])


class AuditEventOut(ORM):
    id: int
    event_id: uuid.UUID
    started_at: datetime
    finished_at: datetime
    duration_ms: int
    user_id: uuid.UUID | None
    username: str | None
    role: str | None
    module: str
    operation: str
    outcome: str
    status_code: int | None
    http_method: str | None
    path: str | None
    resource_type: str | None
    resource_id: str | None
    request_id: str | None
    correlation_id: str | None
    ip: str | None
    changes: dict | None
    error: dict | None
    note: str | None
    hash: str


class VerifyOut(BaseModel):
    ok: bool
    checked: int
    anchor_hash: str
    anchored_at_genesis: bool
    first_broken_id: int | None
    detail: str


class VisitIn(BaseModel):
    """Entrada o salida de un módulo desde la interfaz (Streamlit)."""

    visit_id: str = Field(min_length=8, max_length=64)
    module: str = Field(pattern=r"^(M\d{2}|SYS)$")
    page: str = Field(min_length=1, max_length=120)
    action: Literal["enter", "exit"]
    duration_ms: int = Field(default=0, ge=0, le=86_400_000)


@router.post("/visit", status_code=204, summary="Registrar entrada o salida de un módulo")
def record_visit(body: VisitIn, request: Request, _: Authenticated) -> Response:
    info = audit_info(request)
    info.module = body.module
    info.operation = f"module.{body.action}"
    info.resource_type = "page"
    info.resource_id = body.page[:64]
    info.changes = {"visit_id": body.visit_id, "action": body.action, "duration_ms": body.duration_ms}
    info.note = f"visita={body.visit_id} accion={body.action} duracion_ms={body.duration_ms}"
    info.force = True
    return Response(status_code=204)


def _filtered(
    date_from: datetime | None,
    date_to: datetime | None,
    username: str | None,
    module: str | None,
    operation: str | None,
    outcome: str | None,
    correlation: str | None,
    resource_id: str | None,
):
    stmt = select(AuditEvent)
    if date_from:
        stmt = stmt.where(AuditEvent.started_at >= date_from)
    if date_to:
        stmt = stmt.where(AuditEvent.started_at < date_to)
    if username:
        stmt = stmt.where(func.lower(AuditEvent.username) == username.lower())
    if module:
        stmt = stmt.where(AuditEvent.module == module)
    if operation:
        stmt = stmt.where(AuditEvent.operation.like(f"{operation}%"))
    if outcome:
        stmt = stmt.where(AuditEvent.outcome == outcome)
    if correlation:
        stmt = stmt.where(or_(AuditEvent.correlation_id == correlation, AuditEvent.request_id == correlation))
    if resource_id:
        stmt = stmt.where(AuditEvent.resource_id == resource_id)
    return stmt


@router.get("/events", response_model=Page[AuditEventOut], summary="Consultar bitácora con filtros")
def list_events(
    audit: Annotated[AuditInfo, audited("M12", "audit.query", "audit_event", force=True)],
    _: Annotated[CurrentUser, require("audit:read")],
    db: DbSession,
    date_from: datetime | None = Query(default=None, alias="from"),
    date_to: datetime | None = Query(default=None, alias="to"),
    username: str | None = None,
    module: str | None = None,
    operation: str | None = None,
    outcome: str | None = None,
    correlation: str | None = Query(default=None, description="request_id o correlation_id"),
    resource_id: str | None = None,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> Page[AuditEventOut]:
    stmt = _filtered(date_from, date_to, username, module, operation, outcome, correlation, resource_id)
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(stmt.order_by(AuditEvent.id.desc()).limit(limit).offset(offset)).scalars().all()
    return Page(items=[AuditEventOut.model_validate(r) for r in rows], total=total, limit=limit, offset=offset)


@router.get("/events/export.csv", summary="Exportar bitácora filtrada a CSV")
def export_csv(
    audit: Annotated[AuditInfo, audited("M12", "audit.export_csv", "audit_event", force=True)],
    _: Annotated[CurrentUser, require("audit:export")],
    db: DbSession,
    date_from: datetime | None = Query(default=None, alias="from"),
    date_to: datetime | None = Query(default=None, alias="to"),
    username: str | None = None,
    module: str | None = None,
    operation: str | None = None,
    outcome: str | None = None,
    correlation: str | None = None,
    resource_id: str | None = None,
) -> StreamingResponse:
    stmt = _filtered(date_from, date_to, username, module, operation, outcome, correlation, resource_id).order_by(AuditEvent.id)
    cols = [c for c in AuditEventOut.model_fields]
    rows = db.execute(stmt.limit(100_000)).scalars().all()
    audit.note = f"filas={len(rows)}"
    buf = io.StringIO()
    buf.write("﻿")  # BOM para que Excel detecte UTF-8
    w = csv.writer(buf)
    w.writerow(cols)
    for r in rows:
        w.writerow([getattr(r, c) for c in cols])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="bitacora.csv"'},
    )


@router.post("/verify", response_model=VerifyOut, summary="Verificar integridad de la cadena de hash")
def verify(
    audit: Annotated[AuditInfo, audited("M12", "audit.verify", "audit_event")],
    _: Annotated[CurrentUser, require("audit:verify")],
    db: DbSession,
) -> VerifyOut:
    r = verify_chain(db)
    audit.note = f"ok={r.ok} revisados={r.checked}"
    if not r.ok:
        audit.outcome = "failure"
        audit.extra_error = {"first_broken_id": r.first_broken_id, "detail": r.detail}
    return VerifyOut(**r.__dict__)
