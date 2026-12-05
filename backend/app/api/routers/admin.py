"""M13 · Administración: parámetros, estado del sistema y cola de correo."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text

from app import __version__
from app.api.deps import CurrentUser, DbSession, audited, require
from app.models import Alert, AppSetting, Dataset, IngestBatch, MLExperiment, Observation, Source, Station, User, Variable
from app.services.audit import AuditInfo

router = APIRouter(prefix="/admin", tags=["M13 · Administración"])

KNOWN_KEYS = {
    "audit.retention_days": "Días de retención de la bitácora.",
    "eca.reference": "Norma de referencia para los umbrales ECA.",
    "data.default_origin": "Origen por defecto de los tableros: all | synthetic | real.",
    "alerts.thresholds": "Umbrales de generación de alertas.",
    "ui.compact_synthetic": "Reducir los avisos de datos sintéticos en la interfaz.",
    "llm.provider": "Proveedor de lenguaje por defecto: auto | openai | gemini.",
}


class SettingIn(BaseModel):
    value: dict = Field(description="Objeto JSON con el valor del parámetro")
    description: str | None = Field(default=None, max_length=300)


@router.get("/settings", summary="Parámetros de la aplicación")
def list_settings(
    _: Annotated[CurrentUser, require("admin:config")],
    db: DbSession,
) -> dict:
    rows = db.execute(select(AppSetting).order_by(AppSetting.key)).scalars().all()
    return {
        "items": [
            {"key": r.key, "value": r.value, "description": r.description, "updated_at": r.updated_at.isoformat() if r.updated_at else None}
            for r in rows
        ],
        "known": KNOWN_KEYS,
    }


@router.put("/settings/{key}", summary="Actualizar un parámetro")
def update_setting(
    audit: Annotated[AuditInfo, audited("M13", "admin.setting_update", "app_setting")],
    _: Annotated[CurrentUser, require("admin:config")],
    db: DbSession,
    key: str,
    body: SettingIn,
) -> dict:
    if len(body.value) > 40:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "El valor no puede tener más de 40 claves.")
    setting = db.get(AppSetting, key)
    if setting is None:
        setting = AppSetting(key=key, value=body.value, description=body.description or KNOWN_KEYS.get(key, ""))
        db.add(setting)
    else:
        audit.changes = {"before": setting.value, "after": body.value}
        setting.value = body.value
        if body.description is not None:
            setting.description = body.description
    db.commit()
    db.refresh(setting)
    audit.resource_id = key
    return {"key": setting.key, "value": setting.value, "description": setting.description}


@router.get("/status", summary="Estado y conteos del sistema")
def system_status(
    _: Annotated[CurrentUser, require("admin:config")],
    db: DbSession,
) -> dict:
    def count(model) -> int:
        return int(db.execute(select(func.count()).select_from(model)).scalar_one())

    migration = None
    try:
        migration = db.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    except Exception:  # noqa: BLE001
        migration = None
    alerts_open = int(db.execute(select(func.count(Alert.id)).where(Alert.status == "open")).scalar_one())
    return {
        "version": __version__,
        "migration": migration,
        "counts": {
            "users": count(User),
            "sources": count(Source),
            "stations": count(Station),
            "variables": count(Variable),
            "observations": count(Observation),
            "datasets": count(Dataset),
            "ingest_batches": count(IngestBatch),
            "experiments": count(MLExperiment),
            "alerts_open": alerts_open,
        },
    }
