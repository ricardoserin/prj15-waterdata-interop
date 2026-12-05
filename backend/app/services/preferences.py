"""Preferencias de interfaz persistidas en la tabla de configuración (app_setting)."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.models import AppSetting

COMPACT_KEY = "ui.compact_synthetic"
PROVIDER_KEY = "llm.provider"
PROVIDERS = ("auto", "openai", "gemini", "mock")

DEFAULTS = {COMPACT_KEY: {"enabled": False}, PROVIDER_KEY: {"provider": "auto"}}


def _get(db: Session, key: str) -> dict:
    row = db.get(AppSetting, key)
    if row is None:
        row = AppSetting(key=key, value=dict(DEFAULTS[key]))
        db.add(row)
        db.commit()
        db.refresh(row)
    return row.value or {}


def read_all(db: Session) -> dict:
    compact = bool(_get(db, COMPACT_KEY).get("enabled", False))
    provider = str(_get(db, PROVIDER_KEY).get("provider", "auto"))
    if provider not in PROVIDERS:
        provider = "auto"
    return {"compact_synthetic": compact, "llm_provider": provider}


def update(db: Session, *, compact_synthetic: bool | None = None, llm_provider: str | None = None) -> dict:
    if compact_synthetic is not None:
        row = db.get(AppSetting, COMPACT_KEY)
        if row is None:
            row = AppSetting(key=COMPACT_KEY, value={"enabled": compact_synthetic})
            db.add(row)
        else:
            row.value = {"enabled": bool(compact_synthetic)}
    if llm_provider is not None:
        if llm_provider not in PROVIDERS:
            raise ValueError("Proveedor no válido.")
        row = db.get(AppSetting, PROVIDER_KEY)
        if row is None:
            row = AppSetting(key=PROVIDER_KEY, value={"provider": llm_provider})
            db.add(row)
        else:
            row.value = {"provider": llm_provider}
    db.commit()
    return read_all(db)
