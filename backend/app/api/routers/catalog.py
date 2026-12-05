from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, or_, select

from app.api.deps import CurrentUser, DbSession, audited, require
from app.models import Dataset, DatasetVersion, Observation, Source, Station, Variable
from app.schemas.catalog import DatasetUpdate, ObservationOut, SourceCreate, SourceOut, SourceUpdate, StationOut, VariableOut
from app.schemas.common import Page
from app.services import catalog as catalog_svc
from app.services.audit import AuditInfo

router = APIRouter(tags=["M02 · Catálogo de fuentes y estaciones"])
data_router = APIRouter(tags=["M04 · Datos normalizados"])

Origin = Literal["all", "synthetic", "real"]


@router.get("/sources", response_model=Page[SourceOut], summary="Buscar fuentes")
def list_sources(
    _: Annotated[CurrentUser, require("sources:read")],
    db: DbSession,
    q: str | None = Query(default=None, max_length=100, description="Texto en código, nombre, institución o descripción"),
    access_type: str | None = None,
    status_: str | None = Query(default=None, alias="status"),
    theme: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> Page[SourceOut]:
    stmt = select(Source)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(
            or_(
                func.lower(Source.code).like(like),
                func.lower(Source.name).like(like),
                func.lower(Source.institution).like(like),
                func.lower(Source.description).like(like),
            )
        )
    if access_type:
        stmt = stmt.where(Source.access_type == access_type)
    if status_:
        stmt = stmt.where(Source.status == status_)
    if theme:
        stmt = stmt.where(Source.themes.any(theme))
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(stmt.order_by(Source.code).limit(limit).offset(offset)).scalars().all()
    ds, st = catalog_svc.source_counts(db)
    return Page(items=[SourceOut(**catalog_svc.to_out(s, ds, st)) for s in rows], total=total, limit=limit, offset=offset)


@router.get("/sources/{source_id}", response_model=SourceOut, summary="Ficha de fuente")
def get_source(_: Annotated[CurrentUser, require("sources:read")], source_id: int, db: DbSession) -> SourceOut:
    src = db.get(Source, source_id)
    if src is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Fuente no encontrada")
    ds, st = catalog_svc.source_counts(db)
    return SourceOut(**catalog_svc.to_out(src, ds, st))


@router.post("/sources", response_model=SourceOut, status_code=201, summary="Registrar fuente")
def create_source(
    audit: Annotated[AuditInfo, audited("M02", "source.create", "source")],
    current: Annotated[CurrentUser, require("sources:write")],
    body: SourceCreate,
    db: DbSession,
) -> SourceOut:
    if db.execute(select(Source.id).where(Source.code == body.code)).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "Ya existe una fuente con ese código")
    data = body.model_dump()
    data["url"] = str(data["url"]) if data.get("url") else None
    src = Source(**data, created_by=current.user.id)
    db.add(src)
    db.commit()
    audit.resource_id = str(src.id)
    audit.changes = {"code": src.code, "name": src.name, "institution": src.institution}
    ds, st = catalog_svc.source_counts(db)
    return SourceOut(**catalog_svc.to_out(src, ds, st))


@router.patch("/sources/{source_id}", response_model=SourceOut, summary="Editar fuente")
def update_source(
    audit: Annotated[AuditInfo, audited("M02", "source.update", "source")],
    _: Annotated[CurrentUser, require("sources:write")],
    source_id: int,
    body: SourceUpdate,
    db: DbSession,
) -> SourceOut:
    src = db.get(Source, source_id)
    if src is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Fuente no encontrada")
    audit.resource_id = str(src.id)
    audit.changes = catalog_svc.apply_update(src, body.model_dump(exclude_unset=True))
    db.commit()
    ds, st = catalog_svc.source_counts(db)
    return SourceOut(**catalog_svc.to_out(src, ds, st))


def _dataset_out(db: DbSession, d: Dataset) -> dict:
    versions = db.execute(
        select(DatasetVersion).where(DatasetVersion.dataset_id == d.id).order_by(DatasetVersion.version.desc())
    ).scalars().all()
    record_count = sum(v.record_count for v in versions)
    filled = sum(1 for x in (d.title, d.description, d.license, d.theme) if x)
    return {
        "id": d.id,
        "code": d.code,
        "title": d.title,
        "description": d.description,
        "source_code": d.source.code,
        "origin": d.origin,
        "license": d.license,
        "theme": d.theme,
        "record_count": record_count,
        "versions": [
            {
                "version": v.version,
                "record_count": v.record_count,
                "file_name": v.file_name,
                "checksum": v.checksum_sha256,
                "created_at": v.created_at.isoformat() if v.created_at else None,
            }
            for v in versions
        ],
        "metadata_completeness": round(filled / 4.0, 2),
    }


@router.get("/datasets", summary="Listar datasets con su fuente, versiones y completitud de metadatos")
def list_datasets(
    _: Annotated[CurrentUser, require("sources:read")],
    db: DbSession,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> Page:
    total = db.execute(select(func.count()).select_from(Dataset)).scalar_one()
    rows = db.execute(select(Dataset).order_by(Dataset.code).limit(limit).offset(offset)).scalars().all()
    return Page(items=[_dataset_out(db, d) for d in rows], total=total, limit=limit, offset=offset)


@router.patch("/datasets/{dataset_id}", summary="Editar metadatos de un dataset")
def update_dataset(
    audit: Annotated[AuditInfo, audited("M02", "dataset.update", "dataset")],
    _: Annotated[CurrentUser, require("sources:write")],
    dataset_id: int,
    body: DatasetUpdate,
    db: DbSession,
) -> dict:
    d = db.get(Dataset, dataset_id)
    if d is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Dataset no encontrado")
    audit.resource_id = str(d.id)
    changes: dict[str, dict[str, str | None]] = {}
    for field in ("title", "description", "license", "theme"):
        value = getattr(body, field)
        if value is not None:
            old = getattr(d, field)
            if value != old:
                setattr(d, field, value)
                changes[field] = {"old": old, "new": value}
    if changes:
        db.commit()
        audit.changes = changes
    else:
        audit.changes = {}
    return _dataset_out(db, d)


def _station_out(s: Station) -> StationOut:
    return StationOut(
        id=s.id,
        code=s.code,
        name=s.name,
        source_code=s.source.code,
        station_type=s.station_type,
        latitude=s.latitude,
        longitude=s.longitude,
        altitude_m=s.altitude_m,
        crs_original=s.crs_original,
        basin=s.basin,
        water_body=s.water_body,
        region=s.region,
        province=s.province,
        is_active=s.is_active,
        is_synthetic=s.is_synthetic,
    )


@router.get("/stations", response_model=list[StationOut], summary="Estaciones")
def list_stations(
    _: Annotated[CurrentUser, require("stations:read")],
    db: DbSession,
    source: str | None = None,
    basin: str | None = None,
    station_type: str | None = None,
    origin: Origin = "all",
    bbox: str | None = Query(
        default=None, pattern=r"^-?\d+(\.\d+)?(,-?\d+(\.\d+)?){3}$", description="minLon,minLat,maxLon,maxLat (PostGIS)"
    ),
) -> list[StationOut]:
    stmt = select(Station).join(Source)
    if source:
        stmt = stmt.where(Source.code == source)
    if basin:
        stmt = stmt.where(Station.basin == basin)
    if station_type:
        stmt = stmt.where(Station.station_type == station_type)
    if origin != "all":
        stmt = stmt.where(Station.is_synthetic.is_(origin == "synthetic"))
    if bbox:
        x1, y1, x2, y2 = (float(v) for v in bbox.split(","))
        stmt = stmt.where(func.ST_Intersects(Station.geom, func.ST_MakeEnvelope(x1, y1, x2, y2, 4326)))
    return [_station_out(s) for s in db.execute(stmt.order_by(Station.code)).scalars()]


@data_router.get("/variables", response_model=list[VariableOut], summary="Variables canónicas con umbral ECA")
def list_variables(_: Annotated[CurrentUser, require("data:read")], db: DbSession, domain: str | None = None) -> list[VariableOut]:
    stmt = select(Variable).order_by(Variable.domain, Variable.code)
    if domain:
        stmt = stmt.where(Variable.domain == domain)
    return [VariableOut.model_validate(v) for v in db.execute(stmt).scalars()]


def exceeds(value: float | None, v: Variable) -> bool | None:
    if value is None or (v.eca_min is None and v.eca_max is None):
        return None
    return (v.eca_min is not None and value < v.eca_min) or (v.eca_max is not None and value > v.eca_max)


@data_router.get("/observations", response_model=Page[ObservationOut], summary="Consultar observaciones normalizadas")
def list_observations(
    _: Annotated[CurrentUser, require("data:read")],
    db: DbSession,
    station: str | None = None,
    variable: str | None = None,
    source: str | None = None,
    date_from: datetime | None = Query(default=None, alias="from"),
    date_to: datetime | None = Query(default=None, alias="to"),
    origin: Origin = "all",
    quality: str | None = None,
    limit: int = Query(default=100, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
) -> Page[ObservationOut]:
    conds = []
    if station:
        conds.append(Station.code == station)
    if variable:
        conds.append(Variable.code == variable)
    if source:
        conds.append(Source.code == source)
    if date_from:
        conds.append(Observation.observed_at >= date_from)
    if date_to:
        conds.append(Observation.observed_at < date_to)
    if origin != "all":
        conds.append(Observation.is_synthetic.is_(origin == "synthetic"))
    if quality:
        conds.append(Observation.quality_flag == quality)
    base = (
        select(Observation, Station, Variable, Dataset.code, DatasetVersion.version)
        .join(Station, Observation.station_id == Station.id)
        .join(Variable, Observation.variable_id == Variable.id)
        .join(DatasetVersion, Observation.dataset_version_id == DatasetVersion.id)
        .join(Dataset, DatasetVersion.dataset_id == Dataset.id)
        .join(Source, Dataset.source_id == Source.id)
        .where(*conds)
    )
    total = db.execute(select(func.count()).select_from(base.with_only_columns(Observation.id).subquery())).scalar_one()
    rows = db.execute(base.order_by(Observation.observed_at.desc(), Observation.id).limit(limit).offset(offset)).all()
    items = [
        ObservationOut(
            id=o.id,
            station_code=s.code,
            variable_code=v.code,
            observed_at=o.observed_at,
            value=o.value,
            unit=v.canonical_unit,
            raw_value=o.raw_value,
            raw_unit=o.raw_unit,
            quality_flag=o.quality_flag,
            exceeds_eca=exceeds(o.value, v),
            dataset_code=dcode,
            dataset_version=dver,
            is_synthetic=o.is_synthetic,
        )
        for o, s, v, dcode, dver in rows
    ]
    return Page(items=items, total=total, limit=limit, offset=offset)
