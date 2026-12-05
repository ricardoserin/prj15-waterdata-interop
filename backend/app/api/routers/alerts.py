"""M15 · Alertas operativas."""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.alerts import service
from app.api.deps import CurrentUser, DbSession, audited, require
from app.models import Alert
from app.services.audit import AuditInfo

router = APIRouter(prefix="/alerts", tags=["M15 · Alertas"])


class CloseIn(BaseModel):
    note: str | None = Field(default=None, max_length=1000)


@router.get("", summary="Listar alertas")
def list_alerts(
    _: Annotated[CurrentUser, require("alerts:read")],
    db: DbSession,
    status_: Literal["open", "ack", "closed", "all"] = Query(default="open", alias="status"),
    severity: Literal["info", "warning", "critical"] | None = None,
    limit: int = Query(default=50, ge=1, le=200),
) -> dict:
    stmt = select(Alert)
    if status_ != "all":
        stmt = stmt.where(Alert.status == status_)
    if severity:
        stmt = stmt.where(Alert.severity == severity)
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(stmt.order_by(Alert.created_at.desc()).limit(limit)).scalars().all()
    return {"items": [service._out(a) for a in rows], "total": total, "limit": limit}


@router.get("/summary", summary="Conteo por estado y severidad")
def summary(
    _: Annotated[CurrentUser, require("alerts:read")],
    db: DbSession,
) -> dict:
    rows = db.execute(select(Alert.status, Alert.severity, func.count(Alert.id)).group_by(Alert.status, Alert.severity)).all()
    out = {"open": {"info": 0, "warning": 0, "critical": 0}, "ack": {"info": 0, "warning": 0, "critical": 0}, "closed": {"info": 0, "warning": 0, "critical": 0}}
    for state, severity, count in rows:
        out.setdefault(state, {})[severity] = int(count)
    out["total_open"] = sum(out["open"].values())
    return out


@router.post("/evaluate", summary="Evaluar reglas y generar alertas")
def evaluate(
    audit: Annotated[AuditInfo, audited("M15", "alert.evaluate", "alert")],
    current: Annotated[CurrentUser, require("alerts:manage")],
    db: DbSession,
) -> dict:
    result = service.evaluate(db, current.user.username)
    audit.note = f"creadas={result['created']} umbrales={result['thresholds']}"
    return result


@router.post("/{alert_id}/ack", summary="Reconocer una alerta")
def acknowledge(
    audit: Annotated[AuditInfo, audited("M15", "alert.ack", "alert")],
    current: Annotated[CurrentUser, require("alerts:manage")],
    db: DbSession,
    alert_id: str,
) -> dict:
    alert = _get(db, alert_id)
    try:
        updated = service.acknowledge(db, alert, current.user.username)
    except ValueError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    audit.resource_id = str(updated.id)
    return service._out(updated)


@router.post("/{alert_id}/close", summary="Cerrar una alerta")
def close(
    audit: Annotated[AuditInfo, audited("M15", "alert.close", "alert")],
    current: Annotated[CurrentUser, require("alerts:manage")],
    db: DbSession,
    alert_id: str,
    body: CloseIn,
) -> dict:
    alert = _get(db, alert_id)
    try:
        updated = service.close(db, alert, current.user.username, body.note)
    except ValueError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    audit.resource_id = str(updated.id)
    audit.note = f"nota={body.note or ''}"[:300]
    return service._out(updated)


def _get(db, alert_id: str) -> Alert:
    try:
        key = uuid.UUID(alert_id)
    except ValueError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Alerta no encontrada") from None
    alert = db.get(Alert, key)
    if alert is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Alerta no encontrada")
    return alert
