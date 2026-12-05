"""M09 · Lenguaje natural: estado, redacción de interpretaciones y asistente de consulta."""

from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import CurrentUser, DbSession, audited, require
from app.llm import client, service
from app.services.audit import AuditInfo

router = APIRouter(prefix="/llm", tags=["M09 · Lenguaje natural"])


class NarrateIn(BaseModel):
    context: dict = Field(description="Contexto estructurado de la tabla o figura (título, fuente, interpretación)")
    kind: Literal["figura", "tabla", "resumen"] = "figura"
    provider: Literal["auto", "openai", "gemini", "mock"] = "auto"


class AskIn(BaseModel):
    question: str = Field(min_length=2, max_length=500)
    provider: Literal["auto", "openai", "gemini", "mock"] = "auto"


@router.get("/status", summary="Proveedor de lenguaje configurado (sin secretos)")
def llm_status(_: Annotated[CurrentUser, require("data:read")]) -> dict:
    return client.status()


@router.post("/narrate", summary="Redactar la interpretación con el modelo externo")
def narrate(
    audit: Annotated[AuditInfo, audited("M09", "llm.narrate", "interpretation")],
    _: Annotated[CurrentUser, require("data:read")],
    body: NarrateIn,
) -> dict:
    try:
        result = service.narrate(body.context, body.kind, body.provider)
    except client.LLMError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from None
    audit.note = f"provider={result['provider']} model={result['model']} latency={result['latency_ms']}"
    return result


@router.post("/ask", summary="Preguntar en lenguaje natural (consulta guiada)")
def ask(
    audit: Annotated[AuditInfo, audited("M09", "llm.ask", "query")],
    _: Annotated[CurrentUser, require("data:read")],
    db: DbSession,
    body: AskIn,
) -> dict:
    try:
        result = service.ask(db, body.question, body.provider)
    except client.LLMError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    audit.note = (
        f"provider={result['provider']} model={result['model']} intent={result['plan']['intent']} "
        f"fallback={result['used_fallback']}"
    )
    return result
