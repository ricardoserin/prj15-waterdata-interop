from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int


class Interpretation(BaseModel):
    """Texto al pie obligatorio de cada tabla o figura (regla de interpretabilidad)."""

    resumen: str
    hallazgos: list[str] = Field(default_factory=list)
    significado: str
    limitaciones: list[str] = Field(default_factory=list)
