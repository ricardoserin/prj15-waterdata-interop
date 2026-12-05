from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, status

from app.api.deps import CurrentUser, DbSession, require
from app.services import eda as eda_svc

router = APIRouter(prefix="/eda", tags=["M07 · Análisis exploratorio"])

Origin = Literal["all", "synthetic", "real"]


def _filters(origin: str, source: str | None, basin: str | None, date_from: datetime | None, date_to: datetime | None) -> eda_svc.Filters:
    return eda_svc.Filters(origin=origin, source=source, basin=basin, date_from=date_from, date_to=date_to)


@router.get("/summary", summary="Descriptivos, faltantes, atípicos y duplicados por variable")
def summary(
    _: Annotated[CurrentUser, require("eda:read")],
    db: DbSession,
    origin: Origin = "all",
    source: str | None = None,
    basin: str | None = None,
    date_from: datetime | None = Query(default=None, alias="from"),
    date_to: datetime | None = Query(default=None, alias="to"),
) -> dict:
    return eda_svc.summary(db, _filters(origin, source, basin, date_from, date_to))


@router.get("/correlation", summary="Matriz de correlaciones de Spearman entre variables")
def correlation(
    _: Annotated[CurrentUser, require("eda:read")],
    db: DbSession,
    variables: str = Query(min_length=2, description="Códigos separados por coma (mínimo dos)"),
    origin: Origin = "all",
    source: str | None = None,
    basin: str | None = None,
    date_from: datetime | None = Query(default=None, alias="from"),
    date_to: datetime | None = Query(default=None, alias="to"),
) -> dict:
    codes = [c.strip().upper() for c in variables.split(",") if c.strip()]
    if len(codes) > 12:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Seleccione como máximo 12 variables")
    return eda_svc.correlation(db, _filters(origin, source, basin, date_from, date_to), codes)


@router.get("/distribution", summary="Histograma, cuantiles y atípicos de una variable")
def distribution(
    _: Annotated[CurrentUser, require("eda:read")],
    db: DbSession,
    variable: str,
    bins: int = Query(default=24, ge=5, le=60),
    origin: Origin = "all",
    source: str | None = None,
    basin: str | None = None,
    date_from: datetime | None = Query(default=None, alias="from"),
    date_to: datetime | None = Query(default=None, alias="to"),
) -> dict:
    out = eda_svc.distribution(db, _filters(origin, source, basin, date_from, date_to), variable.upper(), bins)
    if out is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Variable sin datos para los filtros seleccionados")
    return out
