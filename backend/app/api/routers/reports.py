"""M11 · Informes en PDF, DOCX y XLSX con la misma fuente de datos."""

import io
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import StreamingResponse

from app.api.deps import CurrentUser, DbSession, audited, require
from app.reports import content, docx_report, pdf, xlsx_report
from app.services.audit import AuditInfo

router = APIRouter(prefix="/reports", tags=["M11 · Informes"])

RENDERERS = {
    "pdf": (pdf.render, "application/pdf"),
    "docx": (docx_report.render, "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    "xlsx": (xlsx_report.render, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
}


@router.get("/{kind}.{fmt}", summary="Generar y descargar un informe")
def download_report(
    audit: Annotated[AuditInfo, audited("M11", "report.generate", "report", force=True)],
    current: Annotated[CurrentUser, require("reports:generate")],
    db: DbSession,
    kind: Literal["operational", "management", "scientific", "audit"],
    fmt: Literal["pdf", "docx", "xlsx"],
    origin: Literal["all", "synthetic", "real"] = "all",
    source: str | None = None,
    basin: str | None = None,
    date_from: datetime | None = Query(default=None, alias="from"),
    date_to: datetime | None = Query(default=None, alias="to"),
    experiment_id: str | None = None,
    narrate: bool = Query(default=False, description="Añade un resumen narrativo generado con el modelo externo"),
    provider: Literal["auto", "openai", "gemini", "mock"] = Query(default="auto", description="Proveedor para el resumen narrativo"),
) -> StreamingResponse:
    render, media_type = RENDERERS[fmt]
    try:
        report = content.build(
            db,
            kind,
            username=current.user.username,
            origin=origin,
            source=source,
            basin=basin,
            date_from=date_from,
            date_to=date_to,
            experiment_id=experiment_id,
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from None

    if narrate:
        report.notes.insert(0, _llm_summary(report, provider))

    data = render(report)
    filename = f"{report.filename_base}.{fmt}"
    audit.resource_id = filename
    audit.note = f"{kind} {fmt} tablas={len(report.tables)} figuras={len(report.figures)} bytes={len(data)} narrate={narrate}"
    return StreamingResponse(
        io.BytesIO(data),
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _llm_summary(report, provider: str = "auto") -> str:
    from app.llm import client, service

    try:
        result = service.narrate(
            {
                "kind": "resumen",
                "titulo": report.title,
                "indicadores": report.kpis,
                "tablas": len(report.tables),
                "figuras": len(report.figures),
                "filtros": report.filters,
            },
            "resumen",
            provider,
        )
        return f"[Resumen generado con IA · {result['provider']}/{result['model']}] {result['text']}"
    except client.LLMError as exc:
        return f"[No se pudo generar el resumen con IA: {exc}]"
