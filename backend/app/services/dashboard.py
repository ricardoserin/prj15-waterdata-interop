"""Consultas agregadas del dashboard inicial (M10) con interpretación (RNF5)."""

from datetime import datetime

import numpy as np
from scipy import stats
from sqlalchemy import Float, and_, case, cast, false, func, or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Dataset, DatasetVersion, Observation, Source, Station, Variable
from app.services import interpretation as interp
from app.services.catalog import metadata_completeness

STATION_TYPE_BY_DOMAIN = {"calidad_agua": "calidad_agua", "meteorologia": "meteorologica"}
MONTHS_ES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre")


class Filters:
    def __init__(
        self,
        origin: str = "all",
        source: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        basin: str | None = None,
    ):
        self.origin, self.source, self.date_from, self.date_to, self.basin = origin, source, date_from, date_to, basin

    def conds(self) -> list:
        c = []
        if self.origin != "all":
            c.append(Observation.is_synthetic.is_(self.origin == "synthetic"))
        if self.date_from:
            c.append(Observation.observed_at >= self.date_from)
        if self.date_to:
            c.append(Observation.observed_at < self.date_to)
        if self.source:
            c.append(Source.code == self.source)
        if self.basin:
            c.append(Station.basin == self.basin)
        return c

    def joined(self, stmt):
        return (
            stmt.join(Station, Observation.station_id == Station.id)
            .join(DatasetVersion, Observation.dataset_version_id == DatasetVersion.id)
            .join(Dataset, DatasetVersion.dataset_id == Dataset.id)
            .join(Source, Dataset.source_id == Source.id)
            .where(*self.conds())
        )


def _exceed_expr():
    return or_(
        and_(Variable.eca_min.is_not(None), Observation.value < Variable.eca_min),
        and_(Variable.eca_max.is_not(None), Observation.value > Variable.eca_max),
    )


def _has_eca():
    return or_(Variable.eca_min.is_not(None), Variable.eca_max.is_not(None))


def summary(db: Session, f: Filters) -> dict:
    q = f.joined(
        select(
            func.count(Observation.id),
            func.count(func.distinct(Observation.station_id)),
            func.count(func.distinct(Observation.variable_id)),
            func.min(Observation.observed_at),
            func.max(Observation.observed_at),
            func.sum(case((Observation.is_synthetic, 1), else_=0)),
            func.sum(case((_has_eca(), 1), else_=0)),
            func.sum(case((and_(_has_eca(), _exceed_expr()), 1), else_=0)),
        )
        .select_from(Observation)
        .join(Variable, Observation.variable_id == Variable.id)
    )
    n, n_st, n_var, t0, t1, n_syn, n_eca, n_exc = db.execute(q).one()
    n, n_syn, n_eca, n_exc = int(n or 0), int(n_syn or 0), int(n_eca or 0), int(n_exc or 0)
    sources = db.execute(select(Source)).scalars().all()
    completeness = [metadata_completeness(s) for s in sources]
    total_obs_all = db.execute(select(func.count(Observation.id))).scalar_one()
    with_lineage = db.execute(select(func.count(Observation.id)).where(Observation.dataset_version_id.is_not(None))).scalar_one()
    rate = (n_exc / n_eca) if n_eca else None
    k = {
        "observations": n,
        "stations": int(n_st or 0),
        "stations_total": db.execute(select(func.count(Station.id)).where(Station.is_active.is_(True))).scalar_one(),
        "variables": int(n_var or 0),
        "sources": len(sources),
        "sources_verified": sum(1 for s in sources if s.verification_status == "verificada"),
        "datasets": db.execute(select(func.count(Dataset.id))).scalar_one(),
        "period_start": t0,
        "period_end": t1,
        "synthetic_share": (n_syn / n) if n else 0.0,
        "metadata_completeness": (sum(completeness) / len(completeness)) if completeness else None,
        "lineage_coverage": (with_lineage / total_obs_all) if total_obs_all else None,
        "observations_with_eca": n_eca,
        "exceedances": n_exc,
        "exceedance_rate": rate,
        "exceedance_ci": interp.wilson_ci(n_exc, n_eca) if n_eca else None,
    }
    return {"kpis": k, "interpretation": interp.summary(k, k["synthetic_share"])}


def _var(db: Session, code: str) -> Variable | None:
    return db.execute(select(Variable).where(Variable.code == code)).scalar_one_or_none()


def _var_dict(v: Variable) -> dict:
    return {c: getattr(v, c) for c in ("code", "name", "canonical_unit", "eca_min", "eca_max", "eca_reference", "domain")}


def timeseries(db: Session, f: Filters, variable: str, station: str | None = None) -> dict | None:
    v = _var(db, variable)
    if v is None:
        return None
    month = func.date_trunc("month", func.timezone(get_settings().display_timezone, Observation.observed_at)).label("month")
    stmt = f.joined(
        select(
            month,
            func.avg(Observation.value),
            func.min(Observation.value),
            func.max(Observation.value),
            func.count(Observation.id),
            func.bool_or(Observation.is_synthetic),
        ).select_from(Observation)
    ).where(Observation.variable_id == v.id, Observation.value.is_not(None))
    if station:
        stmt = stmt.where(Station.code == station)
    rows = db.execute(stmt.group_by(month).order_by(month)).all()
    points = []
    for m, mean, mn, mx, n, syn in rows:
        exceeds = (v.eca_min is not None and mean < v.eca_min) or (v.eca_max is not None and mean > v.eca_max)
        points.append(
            {
                "month": m.strftime("%Y-%m"),
                "mean": float(mean),
                "min": float(mn),
                "max": float(mx),
                "n": int(n),
                "exceeds": bool(exceeds),
                "synthetic": bool(syn),
            }
        )

    trend = seasonal = None
    if len(points) >= 8:
        y = np.array([p["mean"] for p in points])
        t = np.array([int(p["month"][:4]) + (int(p["month"][5:]) - 1) / 12 for p in points])
        tau, p_value = stats.kendalltau(t, y)
        slope = stats.theilslopes(y, t).slope
        trend = {
            "tau": float(tau),
            "p_value": float(p_value),
            "slope_per_year": float(slope),
            "method": "Mann-Kendall (Kendall τ) + Theil-Sen",
        }
        by_month: dict[int, list[float]] = {}
        for p in points:
            by_month.setdefault(int(p["month"][5:]), []).append(p["mean"])
        if len(by_month) >= 6:
            avg = {mth: float(np.mean(vals)) for mth, vals in by_month.items()}
            seasonal = {
                "max_month": MONTHS_ES[max(avg, key=avg.get) - 1],
                "min_month": MONTHS_ES[min(avg, key=avg.get) - 1],
                "monthly_mean": {MONTHS_ES[m - 1]: round(x, 4) for m, x in sorted(avg.items())},
            }
    synthetic = any(p["synthetic"] for p in points)
    vd = _var_dict(v)
    return {
        "variable": vd,
        "points": points,
        "trend": trend,
        "seasonality": seasonal,
        "interpretation": interp.timeseries(vd, points, trend, seasonal, synthetic),
    }


def exceedances(db: Session, f: Filters) -> dict:
    stmt = (
        f.joined(
            select(
                Variable.code,
                Variable.name,
                Variable.canonical_unit,
                Variable.eca_min,
                Variable.eca_max,
                func.count(Observation.id),
                func.sum(case((_exceed_expr(), 1), else_=0)),
                func.bool_or(Observation.is_synthetic),
            )
            .select_from(Observation)
            .join(Variable, Observation.variable_id == Variable.id)
        )
        .where(_has_eca(), Observation.value.is_not(None))
        .group_by(Variable.id)
        .order_by(Variable.code)
    )
    rows, synthetic = [], False
    for code, name, unit, emin, emax, n, k, syn in db.execute(stmt).all():
        n, k = int(n), int(k or 0)
        lo, hi = interp.wilson_ci(k, n)
        rows.append(
            {
                "code": code,
                "name": name,
                "unit": unit,
                "eca_min": emin,
                "eca_max": emax,
                "n": n,
                "exceedances": k,
                "rate": k / n if n else 0.0,
                "ci_low": lo,
                "ci_high": hi,
            }
        )
        synthetic = synthetic or bool(syn)
    return {"rows": rows, "interpretation": interp.exceedances(rows, synthetic)}


def station_map(db: Session, f: Filters, variable: str) -> dict | None:
    v = _var(db, variable)
    if v is None:
        return None
    bounds = []
    if v.eca_min is not None:
        bounds.append(Observation.value < v.eca_min)
    if v.eca_max is not None:
        bounds.append(Observation.value > v.eca_max)
    exceed = or_(*bounds) if bounds else false()
    sub = (
        select(
            Observation.station_id.label("sid"),
            func.count(Observation.id).label("n"),
            cast(func.sum(case((exceed, 1), else_=0)), Float).label("k"),
            func.max(Observation.observed_at).label("last_at"),
        )
        .select_from(Observation)
        .join(Station, Observation.station_id == Station.id)
        .join(DatasetVersion, Observation.dataset_version_id == DatasetVersion.id)
        .join(Dataset, DatasetVersion.dataset_id == Dataset.id)
        .join(Source, Dataset.source_id == Source.id)
        .where(Observation.variable_id == v.id, Observation.value.is_not(None), *f.conds())
        .group_by(Observation.station_id)
        .subquery()
    )
    st_stmt = (
        select(Station, sub.c.n, sub.c.k, sub.c.last_at)
        .outerjoin(sub, sub.c.sid == Station.id)
        .join(Source, Station.source_id == Source.id)
    )
    station_type = STATION_TYPE_BY_DOMAIN.get(v.domain)
    if station_type:
        st_stmt = st_stmt.where(Station.station_type == station_type)
    if f.origin != "all":
        st_stmt = st_stmt.where(Station.is_synthetic.is_(f.origin == "synthetic"))
    if f.basin:
        st_stmt = st_stmt.where(Station.basin == f.basin)
    if f.source:
        st_stmt = st_stmt.where(Source.code == f.source)
    has_eca = v.eca_min is not None or v.eca_max is not None
    out = []
    for s, n, k, last_at in db.execute(st_stmt.order_by(Station.code)).all():
        n = int(n or 0)
        out.append(
            {
                "code": s.code,
                "name": s.name,
                "latitude": s.latitude,
                "longitude": s.longitude,
                "basin": s.basin,
                "station_type": s.station_type,
                "is_synthetic": s.is_synthetic,
                "n": n,
                "last_at": last_at,
                "exceedance_rate": (float(k) / n) if (n and has_eca) else None,
            }
        )
    synthetic = any(s["is_synthetic"] for s in out)
    vd = _var_dict(v)
    return {"variable": vd, "stations": out, "interpretation": interp.station_map(vd, out, synthetic)}
