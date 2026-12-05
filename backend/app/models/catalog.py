import uuid
from datetime import datetime

from geoalchemy2 import Geometry
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Computed,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin

ACCESS_TYPES = ("api", "descarga", "portal", "servicio_ogc", "carga_manual")
SOURCE_STATUS = ("activa", "en_evaluacion", "inactiva")
VERIFICATION_STATUS = ("pendiente", "verificada", "sin_acceso")
DATA_ORIGINS = ("synthetic", "real")
QUALITY_FLAGS = ("unchecked", "valid", "suspect", "invalid")


class Source(TimestampMixin, Base):
    """Fuente institucional de datos ambientales (M02)."""

    __tablename__ = "source"
    __table_args__ = (
        CheckConstraint(f"access_type IN {ACCESS_TYPES}", name="access_type"),
        CheckConstraint(f"status IN {SOURCE_STATUS}", name="status"),
        CheckConstraint(f"verification_status IN {VERIFICATION_STATUS}", name="verification_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    institution: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    url: Mapped[str | None] = mapped_column(String(500))
    access_type: Mapped[str] = mapped_column(String(20))
    license: Mapped[str | None] = mapped_column(String(200))
    spatial_coverage: Mapped[str | None] = mapped_column(String(200))
    temporal_coverage: Mapped[str | None] = mapped_column(String(200))
    update_frequency: Mapped[str | None] = mapped_column(String(100))
    formats: Mapped[list[str]] = mapped_column(ARRAY(String(20)), default=list)
    themes: Mapped[list[str]] = mapped_column(ARRAY(String(40)), default=list)
    restrictions: Mapped[str | None] = mapped_column(Text)
    contact: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default="en_evaluacion")
    verification_status: Mapped[str] = mapped_column(String(20), default="pendiente")
    verification_notes: Mapped[str | None] = mapped_column(Text)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class Station(TimestampMixin, Base):
    __tablename__ = "station"
    __table_args__ = (
        CheckConstraint("latitude BETWEEN -90 AND 90", name="lat_range"),
        CheckConstraint("longitude BETWEEN -180 AND 180", name="lon_range"),
        Index("ix_station_geom", "geom", postgresql_using="gist"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    source_id: Mapped[int] = mapped_column(ForeignKey("source.id"), index=True)
    station_type: Mapped[str] = mapped_column(String(40))
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)
    altitude_m: Mapped[float | None] = mapped_column(Float)
    geom = mapped_column(
        Geometry("POINT", srid=4326, spatial_index=False),
        Computed("ST_SetSRID(ST_MakePoint(longitude, latitude), 4326)", persisted=True),
    )
    crs_original: Mapped[str] = mapped_column(String(20), default="EPSG:4326")
    basin: Mapped[str | None] = mapped_column(String(100))
    water_body: Mapped[str | None] = mapped_column(String(100))
    region: Mapped[str | None] = mapped_column(String(100))
    province: Mapped[str | None] = mapped_column(String(100))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)

    source: Mapped[Source] = relationship(lazy="joined")


class Variable(Base):
    __tablename__ = "variable"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    domain: Mapped[str] = mapped_column(String(32))
    canonical_unit: Mapped[str] = mapped_column(String(32))
    description: Mapped[str] = mapped_column(Text, default="")
    valid_min: Mapped[float | None] = mapped_column(Float)
    valid_max: Mapped[float | None] = mapped_column(Float)
    eca_min: Mapped[float | None] = mapped_column(Float)
    eca_max: Mapped[float | None] = mapped_column(Float)
    eca_reference: Mapped[str | None] = mapped_column(String(200))


class Dataset(TimestampMixin, Base):
    __tablename__ = "dataset"
    __table_args__ = (CheckConstraint(f"origin IN {DATA_ORIGINS}", name="origin"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(64), unique=True)
    title: Mapped[str] = mapped_column(String(250))
    description: Mapped[str] = mapped_column(Text, default="")
    source_id: Mapped[int] = mapped_column(ForeignKey("source.id"), index=True)
    origin: Mapped[str] = mapped_column(String(12))
    license: Mapped[str | None] = mapped_column(String(200))
    theme: Mapped[str | None] = mapped_column(String(40))
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))

    source: Mapped[Source] = relationship(lazy="joined")


class DatasetVersion(Base):
    __tablename__ = "dataset_version"
    __table_args__ = (UniqueConstraint("dataset_id", "version"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    dataset_id: Mapped[int] = mapped_column(ForeignKey("dataset.id", ondelete="RESTRICT"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    checksum_sha256: Mapped[str] = mapped_column(String(64))
    record_count: Mapped[int] = mapped_column(Integer, default=0)
    file_name: Mapped[str | None] = mapped_column(String(255))
    params: Mapped[dict] = mapped_column(JSONB, default=dict)
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))

    dataset: Mapped[Dataset] = relationship(lazy="joined")


class Observation(Base):
    """Observación en unidad canónica, con valor y unidad originales para comparación."""

    __tablename__ = "observation"
    __table_args__ = (
        UniqueConstraint("station_id", "variable_id", "observed_at", "dataset_version_id", name="uq_observation_key"),
        CheckConstraint(f"quality_flag IN {QUALITY_FLAGS}", name="quality_flag"),
        Index("ix_observation_var_time", "variable_id", "observed_at"),
        Index("ix_observation_station_time", "station_id", "observed_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    station_id: Mapped[int] = mapped_column(ForeignKey("station.id"))
    variable_id: Mapped[int] = mapped_column(ForeignKey("variable.id"))
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    value: Mapped[float | None] = mapped_column(Float)
    raw_value: Mapped[str | None] = mapped_column(String(64))
    raw_unit: Mapped[str | None] = mapped_column(String(32))
    dataset_version_id: Mapped[int] = mapped_column(ForeignKey("dataset_version.id", ondelete="RESTRICT"), index=True)
    quality_flag: Mapped[str] = mapped_column(String(12), default="unchecked")
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
