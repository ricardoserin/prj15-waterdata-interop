"""Catálogo de fuentes (M02): completitud de metadatos y serialización."""

from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Dataset, Source, Station
from app.services.audit import diff

# Campos obligatorios de la ficha de fuente. Base del KPI "completitud de metadatos".
REQUIRED_SOURCE_FIELDS = (
    "name",
    "institution",
    "description",
    "url",
    "access_type",
    "license",
    "spatial_coverage",
    "temporal_coverage",
    "update_frequency",
    "formats",
    "themes",
    "contact",
)

SOURCE_EDITABLE = (
    "name",
    "institution",
    "description",
    "url",
    "access_type",
    "license",
    "spatial_coverage",
    "temporal_coverage",
    "update_frequency",
    "formats",
    "themes",
    "restrictions",
    "contact",
    "status",
    "verification_status",
    "verification_notes",
)


def _filled(value) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple)):
        return len(value) > 0
    return True


def metadata_completeness(src: Source) -> float:
    filled = sum(_filled(getattr(src, f)) for f in REQUIRED_SOURCE_FIELDS)
    return round(filled / len(REQUIRED_SOURCE_FIELDS), 4)


def source_counts(db: Session) -> tuple[dict[int, int], dict[int, int]]:
    ds = dict(db.execute(select(Dataset.source_id, func.count()).group_by(Dataset.source_id)).all())
    st = dict(db.execute(select(Station.source_id, func.count()).group_by(Station.source_id)).all())
    return ds, st


def to_out(src: Source, ds_counts: dict[int, int], st_counts: dict[int, int]) -> dict:
    data = {c.name: getattr(src, c.name) for c in Source.__table__.columns}
    data["metadata_completeness"] = metadata_completeness(src)
    data["dataset_count"] = ds_counts.get(src.id, 0)
    data["station_count"] = st_counts.get(src.id, 0)
    return data


def _snapshot(src: Source) -> dict:
    return {f: getattr(src, f) for f in SOURCE_EDITABLE}


def apply_update(src: Source, changes: dict) -> dict:
    before = _snapshot(src)
    for field, value in changes.items():
        if field not in SOURCE_EDITABLE:
            continue
        if field == "url" and value is not None:
            value = str(value)
        setattr(src, field, value)
    if changes.get("verification_status") == "verificada" and before["verification_status"] != "verificada":
        src.verified_at = datetime.now(UTC)
    return diff(before, _snapshot(src))
