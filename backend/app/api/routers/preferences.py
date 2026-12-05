"""Preferencias de interfaz: lectura para todos y actualización persistente."""

from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.api.deps import Authenticated, DbSession, audited
from app.llm import client
from app.services import preferences
from app.services.audit import AuditInfo

router = APIRouter(prefix="/preferences", tags=["Preferencias de interfaz"])


class PrefIn(BaseModel):
    compact_synthetic: bool | None = None
    llm_provider: Literal["auto", "openai", "gemini", "mock"] | None = None


@router.get("", summary="Preferencias de interfaz y estado del proveedor de lenguaje")
def read_preferences(_: Authenticated, db: DbSession) -> dict:
    prefs = preferences.read_all(db)
    prefs["llm"] = client.effective_status(prefs["llm_provider"])
    return prefs


@router.put("", summary="Actualizar preferencias de interfaz (persistidas)")
def update_preferences(
    audit: Annotated[AuditInfo, audited("M13", "preference.update", "app_setting")],
    _: Authenticated,
    db: DbSession,
    body: PrefIn,
) -> dict:
    try:
        prefs = preferences.update(db, compact_synthetic=body.compact_synthetic, llm_provider=body.llm_provider)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    audit.note = f"compact_synthetic={prefs['compact_synthetic']} llm_provider={prefs['llm_provider']}"
    prefs["llm"] = client.effective_status(prefs["llm_provider"])
    return prefs
