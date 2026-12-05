from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, status

from app.api.deps import CurrentUser, DbSession, require
from app.services import dashboard as dash

router = APIRouter(prefix="/dashboard", tags=["M10 · Dashboard"])

_ANY_DASHBOARD = ("dashboard:scientific", "dashboard:operational", "dashboard:executive")
Viewer = Annotated[CurrentUser, require(*_ANY_DASHBOARD, any_of=True)]


def _filters(origin: str, source: str | None, date_from: datetime | None, date_to: datetime | None, basin: str | None) -> dash.Filters:
    return dash.Filters(origin=origin, source=source, date_from=date_from, date_to=date_to, basin=basin)


Origin = Literal["all", "synthetic", "real"]


@router.get("/summary", summary="KPIs generales con interpretación")
def summary(
    _: Viewer,
    db: DbSession,
    origin: Origin = "all",
    source: str | None = None,
    basin: str | None = None,
    date_from: datetime | None = Query(default=None, alias="from"),
    date_to: datetime | None = Query(default=None, alias="to"),
) -> dict:
    return dash.summary(db, _filters(origin, source, date_from, date_to, basin))


@router.get("/timeseries", summary="Serie mensual de una variable con tendencia y estacionalidad")
def timeseries(
    _: Viewer,
    db: DbSession,
    variable: str,
    station: str | None = None,
    origin: Origin = "all",
    source: str | None = None,
    basin: str | None = None,
    date_from: datetime | None = Query(default=None, alias="from"),
    date_to: datetime | None = Query(default=None, alias="to"),
) -> dict:
    out = dash.timeseries(db, _filters(origin, source, date_from, date_to, basin), variable, station)
    if out is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Variable no encontrada")
    return out


@router.get("/exceedances", summary="Proporción de excedencias ECA por parámetro (IC 95 % Wilson)")
def exceedances(
    _: Viewer,
    db: DbSession,
    origin: Origin = "all",
    source: str | None = None,
    basin: str | None = None,
    date_from: datetime | None = Query(default=None, alias="from"),
    date_to: datetime | None = Query(default=None, alias="to"),
) -> dict:
    return dash.exceedances(db, _filters(origin, source, date_from, date_to, basin))


@router.get("/map", summary="Estaciones con proporción de excedencias de una variable")
def station_map(
    _: Viewer,
    db: DbSession,
    variable: str,
    origin: Origin = "all",
    source: str | None = None,
    basin: str | None = None,
    date_from: datetime | None = Query(default=None, alias="from"),
    date_to: datetime | None = Query(default=None, alias="to"),
) -> dict:
    out = dash.station_map(db, _filters(origin, source, date_from, date_to, basin), variable)
    if out is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Variable no encontrada")
    return out
