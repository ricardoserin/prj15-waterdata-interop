"""M03 · Conectores de archivo: carga de CSV, XLSX, JSON y GeoJSON."""

import hashlib
import json
import uuid
from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy import func, select

from app.api.deps import CurrentUser, DbSession, audited, require
from app.ingest import parser, service
from app.ingest.parser import MAX_BYTES
from app.models import DatasetVersion, IngestBatch, Source
from app.services.audit import AuditInfo

router = APIRouter(prefix="/ingest", tags=["M03 · Conectores"])


def _out(batch: IngestBatch, db=None, *, full: bool = True) -> dict:
    data = {
        "id": str(batch.id),
        "created_at": batch.created_at.isoformat() if batch.created_at else None,
        "created_by": batch.created_by_username,
        "source_id": batch.source_id,
        "dataset_id": batch.dataset_id,
        "version_id": batch.version_id,
        "version_number": None,
        "file_name": batch.file_name,
        "file_format": batch.file_format,
        "checksum": batch.checksum,
        "rows_received": batch.rows_received,
        "rows_loaded": batch.rows_loaded,
        "rows_rejected": batch.rows_rejected,
        "status": batch.status,
        "notes": batch.notes,
        "stored_path": batch.stored_path,
        "error": batch.error,
    }
    if db is not None and batch.version_id:
        version = db.get(DatasetVersion, batch.version_id)
        data["version_number"] = version.version if version else None
    if full:
        data["mapping"] = batch.mapping
        data["findings"] = batch.findings or []
    return data


@router.post("/batches", status_code=201, summary="Cargar un archivo y registrar el lote")
async def create_batch(
    audit: Annotated[AuditInfo, audited("M03", "ingest.run", "ingest_batch")],
    current: Annotated[CurrentUser, require("data:import")],
    db: DbSession,
    source: Annotated[str, Form()],
    mapping: Annotated[str, Form()],
    file: Annotated[UploadFile, File()],
    notes: Annotated[str | None, Form()] = None,
) -> dict:
    content = await file.read()
    if len(content) > MAX_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "El archivo supera 10 MB.")
    try:
        mapping_data = json.loads(mapping)
    except json.JSONDecodeError:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "El mapeo no es un JSON válido.") from None
    if not isinstance(mapping_data, dict):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "El mapeo debe ser un objeto JSON.")

    try:
        batch = service.run(
            db,
            current.user,
            source_code=source,
            filename=file.filename or "archivo",
            content=content,
            mapping=mapping_data,
            notes=notes,
        )
    except service.IngestDuplicate as exc:
        audit.outcome = "denied"
        audit.note = str(exc)[:300]
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    except service.IngestError as exc:
        audit.outcome = "failure"
        audit.note = str(exc)[:300]
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from None

    audit.resource_id = str(batch.id)
    audit.note = f"archivo={batch.file_name} filas={batch.rows_received} cargadas={batch.rows_loaded} rechazadas={batch.rows_rejected}"
    return _out(batch, db)


@router.post("/preview", summary="Previsualizar columnas y primeras filas de un archivo")
async def preview(
    _: Annotated[CurrentUser, require("data:import")],
    file: Annotated[UploadFile, File()],
) -> dict:
    content = await file.read()
    if len(content) > MAX_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "El archivo supera 10 MB.")
    try:
        frame, file_format = parser.parse(content, file.filename or "archivo")
    except parser.ParseError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from None
    sample = frame.head(8).fillna("").astype(str).to_dict("records")
    return {
        "format": file_format,
        "rows": int(len(frame)),
        "columns": [str(c) for c in frame.columns],
        "sample": sample,
        "checksum": hashlib.sha256(content).hexdigest(),
    }


@router.get("/batches", summary="Historial de cargas")
def list_batches(
    _: Annotated[CurrentUser, require("data:read")],
    db: DbSession,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> dict:
    total = db.execute(select(func.count(IngestBatch.id))).scalar_one()
    rows = db.execute(select(IngestBatch).order_by(IngestBatch.created_at.desc()).limit(limit).offset(offset)).scalars().all()
    items = [_out(r, db, full=False) for r in rows]
    for item, row in zip(items, rows):
        item["source"] = db.execute(select(Source.code).where(Source.id == row.source_id)).scalar_one_or_none()
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/batches/{batch_id}", summary="Detalle de una carga con hallazgos")
def get_batch(
    _: Annotated[CurrentUser, require("data:read")],
    db: DbSession,
    batch_id: str,
) -> dict:
    try:
        key = uuid.UUID(batch_id)
    except ValueError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Lote no encontrado") from None
    batch = db.get(IngestBatch, key)
    if batch is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Lote no encontrado")
    return _out(batch, db)
