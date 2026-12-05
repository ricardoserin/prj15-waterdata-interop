from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, HttpUrl, field_validator

from app.schemas.common import ORM

AccessType = Literal["api", "descarga", "portal", "servicio_ogc", "carga_manual"]
SourceStatus = Literal["activa", "en_evaluacion", "inactiva"]
VerificationStatus = Literal["pendiente", "verificada", "sin_acceso"]


class SourceBase(BaseModel):
    name: str = Field(min_length=3, max_length=200)
    institution: str = Field(min_length=2, max_length=200)
    description: str = Field(default="", max_length=5000)
    url: HttpUrl | None = None
    access_type: AccessType
    license: str | None = Field(default=None, max_length=200)
    spatial_coverage: str | None = Field(default=None, max_length=200)
    temporal_coverage: str | None = Field(default=None, max_length=200)
    update_frequency: str | None = Field(default=None, max_length=100)
    formats: list[str] = Field(default_factory=list, max_length=20)
    themes: list[str] = Field(default_factory=list, max_length=20)
    restrictions: str | None = Field(default=None, max_length=5000)
    contact: str | None = Field(default=None, max_length=200)
    status: SourceStatus = "en_evaluacion"
    verification_status: VerificationStatus = "pendiente"
    verification_notes: str | None = Field(default=None, max_length=5000)

    @field_validator("formats", "themes")
    @classmethod
    def _clean(cls, v: list[str]) -> list[str]:
        out = []
        for item in v:
            item = item.strip()
            if item and item not in out:
                out.append(item[:40])
        return out


class SourceCreate(SourceBase):
    code: str = Field(min_length=2, max_length=32, pattern=r"^[A-Z0-9_-]+$")


class SourceUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=3, max_length=200)
    institution: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    url: HttpUrl | None = None
    access_type: AccessType | None = None
    license: str | None = Field(default=None, max_length=200)
    spatial_coverage: str | None = None
    temporal_coverage: str | None = None
    update_frequency: str | None = None
    formats: list[str] | None = None
    themes: list[str] | None = None
    restrictions: str | None = None
    contact: str | None = None
    status: SourceStatus | None = None
    verification_status: VerificationStatus | None = None
    verification_notes: str | None = None


class DatasetUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=250)
    description: str | None = Field(default=None, max_length=5000)
    license: str | None = Field(default=None, max_length=200)
    theme: str | None = Field(default=None, max_length=40)


class SourceOut(ORM):
    id: int
    code: str
    name: str
    institution: str
    description: str
    url: str | None
    access_type: str
    license: str | None
    spatial_coverage: str | None
    temporal_coverage: str | None
    update_frequency: str | None
    formats: list[str]
    themes: list[str]
    restrictions: str | None
    contact: str | None
    status: str
    verification_status: str
    verification_notes: str | None
    verified_at: datetime | None
    is_synthetic: bool
    created_at: datetime
    updated_at: datetime
    metadata_completeness: float = Field(description="Proporción de campos obligatorios completos (0–1)")
    dataset_count: int = 0
    station_count: int = 0


class StationOut(ORM):
    id: int
    code: str
    name: str
    source_code: str
    station_type: str
    latitude: float
    longitude: float
    altitude_m: float | None
    crs_original: str
    basin: str | None
    water_body: str | None
    region: str | None
    province: str | None
    is_active: bool
    is_synthetic: bool


class VariableOut(ORM):
    id: int
    code: str
    name: str
    domain: str
    canonical_unit: str
    description: str
    valid_min: float | None
    valid_max: float | None
    eca_min: float | None
    eca_max: float | None
    eca_reference: str | None


class ObservationOut(BaseModel):
    id: int
    station_code: str
    variable_code: str
    observed_at: datetime
    value: float | None
    unit: str
    raw_value: str | None
    raw_unit: str | None
    quality_flag: str
    exceeds_eca: bool | None
    dataset_code: str
    dataset_version: int
    is_synthetic: bool
