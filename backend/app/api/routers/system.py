from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import select, text

from app import __version__
from app.api.deps import CurrentUser, DbSession, audited, require
from app.models import EmailOutbox
from app.schemas.common import ORM
from app.services.audit import AuditInfo

router = APIRouter(tags=["Sistema"])


@router.get("/health", summary="Proceso vivo")
def health() -> dict:
    return {"status": "ok", "version": __version__}


@router.get("/health/ready", summary="Dependencias disponibles (base de datos y PostGIS)")
def ready(db: DbSession) -> JSONResponse:
    checks: dict[str, str] = {}
    try:
        db.execute(text("SELECT 1"))
        checks["database"] = "ok"
        checks["postgis"] = db.execute(text("SELECT postgis_lib_version()")).scalar_one()
        checks["migration"] = db.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    except Exception as exc:  # noqa: BLE001
        checks["error"] = type(exc).__name__
        return JSONResponse({"status": "degraded", "checks": checks}, status_code=503)
    return JSONResponse({"status": "ready", "checks": checks})


class OutboxOut(ORM):
    id: int
    to_address: str
    subject: str
    body: str
    backend: str
    status: str
    created_at: datetime


class OutboxPage(BaseModel):
    items: list[OutboxOut]


@router.get("/admin/outbox", response_model=OutboxPage, summary="Bandeja de correo interna (EMAIL_BACKEND=outbox)")
def outbox(
    audit: Annotated[AuditInfo, audited("M13", "admin.outbox_read", "email_outbox", force=True)],
    _: Annotated[CurrentUser, require("admin:config")],
    db: DbSession,
    limit: int = Query(default=20, ge=1, le=100),
) -> OutboxPage:
    rows = db.execute(select(EmailOutbox).order_by(EmailOutbox.id.desc()).limit(limit)).scalars().all()
    return OutboxPage(items=[OutboxOut.model_validate(r) for r in rows])
