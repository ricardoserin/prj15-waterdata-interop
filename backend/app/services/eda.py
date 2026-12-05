"""M07 · Análisis exploratorio de datos (EDA) sobre las observaciones normalizadas.

Devuelve estadísticos, correlaciones y distribuciones calculados con los mismos filtros del tablero,
junto con la interpretación que la interfaz muestra al pie de cada tabla o figura.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Dataset, DatasetVersion, Observation, Source, Station, Variable
from app.schemas.common import Interpretation
from app.services import interpretation as interp

MAX_ROWS = 200_000


@dataclass
class Filters:
    origin: str = "all"
    source: str | None = None
    basin: str | None = None
    date_from: datetime | None = None
    date_to: datetime | None = None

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


def _frame(db: Session, f: Filters) -> pd.DataFrame:
    stmt = (
        select(
            Observation.station_id,
            Observation.variable_id,
            Observation.observed_at,
            Observation.value,
            Observation.is_synthetic,
            Station.code.label("station_code"),
            Station.basin,
            Variable.code.label("variable_code"),
            Variable.name.label("variable_name"),
            Variable.canonical_unit.label("unit"),
            Variable.eca_min,
            Variable.eca_max,
        )
        .join(Station, Observation.station_id == Station.id)
        .join(Variable, Observation.variable_id == Variable.id)
        .join(DatasetVersion, Observation.dataset_version_id == DatasetVersion.id)
        .join(Dataset, DatasetVersion.dataset_id == Dataset.id)
        .join(Source, Dataset.source_id == Source.id)
        .where(*f.conds())
        .limit(MAX_ROWS)
    )
    rows = db.execute(stmt).all()
    return pd.DataFrame(
        rows,
        columns=[
            "station_id",
            "variable_id",
            "observed_at",
            "value",
            "is_synthetic",
            "station_code",
            "basin",
            "variable_code",
            "variable_name",
            "unit",
            "eca_min",
            "eca_max",
        ],
    )


def _iqr_bounds(values: pd.Series) -> tuple[float, float]:
    q1, q3 = np.nanpercentile(values, [25, 75])
    iqr = q3 - q1
    return float(q1 - 1.5 * iqr), float(q3 + 1.5 * iqr)


def summary(db: Session, f: Filters) -> dict:
    df = _frame(db, f)
    if df.empty:
        return {
            "n_observations": 0,
            "n_stations": 0,
            "n_variables": 0,
            "period": [None, None],
            "synthetic_share": 0.0,
            "duplicates": 0,
            "variables": [],
            "interpretation": Interpretation(
                resumen="No hay observaciones para los filtros seleccionados.",
                hallazgos=[],
                significado="Sin datos no es posible describir el conjunto.",
                limitaciones=["Amplíe el periodo o retire filtros."],
            ).model_dump(),
        }

    dup = int(df.duplicated(subset=["station_id", "variable_id", "observed_at"]).sum())
    variables = []
    for code, sub in df.groupby("variable_code", sort=True):
        values = sub["value"].dropna()
        n = int(len(sub))
        missing = int(sub["value"].isna().sum())
        if len(values) == 0:
            variables.append(
                {
                    "code": code,
                    "name": sub["variable_name"].iloc[0],
                    "unit": sub["unit"].iloc[0],
                    "n": n,
                    "missing": missing,
                    "missing_pct": 100.0,
                    "min": None,
                    "p25": None,
                    "median": None,
                    "p75": None,
                    "max": None,
                    "mean": None,
                    "sd": None,
                    "outliers": 0,
                    "outliers_pct": 0.0,
                    "eca_min": None if pd.isna(sub["eca_min"].iloc[0]) else float(sub["eca_min"].iloc[0]),
                    "eca_max": None if pd.isna(sub["eca_max"].iloc[0]) else float(sub["eca_max"].iloc[0]),
                }
            )
            continue
        low, high = _iqr_bounds(values)
        outliers = int(((values < low) | (values > high)).sum())
        variables.append(
            {
                "code": code,
                "name": sub["variable_name"].iloc[0],
                "unit": sub["unit"].iloc[0],
                "n": n,
                "missing": missing,
                "missing_pct": 100.0 * missing / n if n else 0.0,
                "min": float(values.min()),
                "p25": float(np.nanpercentile(values, 25)),
                "median": float(np.nanpercentile(values, 50)),
                "p75": float(np.nanpercentile(values, 75)),
                "max": float(values.max()),
                "mean": float(values.mean()),
                "sd": float(values.std(ddof=1)) if len(values) > 1 else 0.0,
                "outliers": outliers,
                "outliers_pct": 100.0 * outliers / len(values),
                "eca_min": None if pd.isna(sub["eca_min"].iloc[0]) else float(sub["eca_min"].iloc[0]),
                "eca_max": None if pd.isna(sub["eca_max"].iloc[0]) else float(sub["eca_max"].iloc[0]),
            }
        )

    n_obs = int(len(df))
    missing_total = int(df["value"].isna().sum())
    synthetic_share = float(df["is_synthetic"].mean())
    worst_missing = max(variables, key=lambda v: v["missing_pct"])
    most_outliers = max(variables, key=lambda v: v["outliers_pct"])
    highest_cv = None
    best = -1.0
    for v in variables:
        if v["mean"] not in (None, 0) and v["sd"] is not None:
            cv = abs(v["sd"] / v["mean"])
            if cv > best:
                best, highest_cv = cv, v

    hallazgos = [
        f"{len(variables)} variables con datos; {worst_missing['code']} es la de mayor proporción de faltantes ({worst_missing['missing_pct']:.1f} %).",
        f"{missing_total} valores nulos en total ({100 * missing_total / n_obs:.1f} % de las filas).",
    ]
    if highest_cv:
        hallazgos.append(
            f"Mayor variabilidad relativa: {highest_cv['code']} (coeficiente de variación {best:.2f}); conviene revisar su escala antes de modelar."
        )
    if most_outliers["outliers"]:
        hallazgos.append(
            f"{most_outliers['code']} concentra {most_outliers['outliers']} valores atípicos ({most_outliers['outliers_pct']:.1f} %), según el criterio de 1.5 × IQR."
        )
    if dup:
        hallazgos.append(f"{dup} combinaciones estación–variable–fecha están duplicadas y deben resolverse antes de agregar.")

    result = {
        "n_observations": n_obs,
        "n_stations": int(df["station_id"].nunique()),
        "n_variables": len(variables),
        "period": [df["observed_at"].min().isoformat(), df["observed_at"].max().isoformat()],
        "synthetic_share": synthetic_share,
        "duplicates": dup,
        "missing_total": missing_total,
        "variables": variables,
        "interpretation": Interpretation(
            resumen=(
                f"El conjunto filtrado reúne {n_obs:,} observaciones de {len(variables)} variables en "
                f"{df['station_id'].nunique()} estaciones, entre {df['observed_at'].min():%Y-%m-%d} y {df['observed_at'].max():%Y-%m-%d}."
            ),
            hallazgos=hallazgos,
            significado=(
                "Los descriptivos y la proporción de faltantes determinan qué variables pueden compararse y cuáles "
                "requieren imputación o exclusión antes del modelado. Los atípicos no son errores por sí mismos: "
                "se revisan contra el rango físico y la fuente."
            ),
            limitaciones=[
                interp.SYNTHETIC_WARNING if synthetic_share > 0 else "El conjunto no contiene registros sintéticos.",
                "Los cuantiles y el criterio de atípicos (1.5 × IQR) son descriptivos; no prueban anormalidad estadística.",
                interp.ECA_SCOPE,
            ],
        ).model_dump(),
    }
    return result


def correlation(db: Session, f: Filters, codes: list[str], min_pairs: int = 30) -> dict:
    df = _frame(db, f)
    df = df[df["variable_code"].isin(codes)]
    if df.empty or len(codes) < 2:
        return {
            "codes": codes,
            "matrix": [],
            "pairs": [],
            "method": "Spearman",
            "interpretation": Interpretation(
                resumen="Se necesitan al menos dos variables con datos para calcular correlaciones.",
                hallazgos=[],
                significado="Sin pares completos no hay matriz que interpretar.",
                limitaciones=["Seleccione más variables o amplíe el periodo."],
            ).model_dump(),
        }

    pivot = df.pivot_table(index=["station_id", "observed_at"], columns="variable_code", values="value", aggfunc="mean")
    corr = pivot.corr(method="spearman", min_periods=min_pairs)
    counts = pivot.notna().astype(int)
    n_matrix = counts.T.dot(counts)

    present = [c for c in codes if c in corr.columns]
    matrix = [[None if pd.isna(corr.loc[a, b]) else round(float(corr.loc[a, b]), 3) for b in present] for a in present]

    pairs = []
    for i, a in enumerate(present):
        for b in present[i + 1 :]:
            r = corr.loc[a, b]
            if pd.isna(r):
                continue
            pairs.append({"a": a, "b": b, "rho": round(float(r), 3), "n": int(n_matrix.loc[a, b])})
    pairs.sort(key=lambda p: abs(p["rho"]), reverse=True)

    strongest = pairs[0] if pairs else None
    hallazgos = []
    if strongest:
        direction = "directa" if strongest["rho"] > 0 else "inversa"
        hallazgos.append(
            f"Correlación más alta: {strongest['a']}–{strongest['b']} (ρ = {strongest['rho']:.2f}, {direction}, n = {strongest['n']})."
        )
        hallazgos.append(f"{sum(1 for p in pairs if abs(p['rho']) >= 0.7)} pares superan |ρ| ≥ 0.70.")
    if any(p["n"] < min_pairs for p in pairs):
        hallazgos.append(f"Algunos pares tienen menos de {min_pairs} observaciones simultáneas: su coeficiente es inestable.")

    return {
        "codes": present,
        "matrix": matrix,
        "pairs": pairs[:20],
        "method": "Spearman (rho), pares completos",
        "interpretation": Interpretation(
            resumen=(
                f"Matriz de Spearman entre {len(present)} variables, calculada sobre {len(pivot):,} combinaciones "
                "estación–fecha con al menos un valor."
            ),
            hallazgos=hallazgos or ["No hay pares con suficientes observaciones simultáneas."],
            significado=(
                "La correlación resume asociación monótona entre variables; sirve para detectar redundancia y "
                "posibles problemas de multicolinealidad, no para afirmar causalidad."
            ),
            limitaciones=[
                "Spearman exige pares completos: si faltan datos, el coeficiente se calcula con menos casos.",
                "Variables con unidades o escalas distintas pueden correlacionar por tendencia temporal compartida.",
                interp.SYNTHETIC_WARNING if float(df["is_synthetic"].mean()) > 0 else "Sin registros sintéticos.",
            ],
        ).model_dump(),
    }


def distribution(db: Session, f: Filters, code: str, bins: int = 24) -> dict | None:
    df = _frame(db, f)
    sub = df[(df["variable_code"] == code) & df["value"].notna()]
    if sub.empty:
        return None
    values = sub["value"].astype(float)
    low, high = _iqr_bounds(values)
    outliers = sub[(values < low) | (values > high)]
    counts, edges = np.histogram(values, bins=bins)
    eca_min = None if pd.isna(sub["eca_min"].iloc[0]) else float(sub["eca_min"].iloc[0])
    eca_max = None if pd.isna(sub["eca_max"].iloc[0]) else float(sub["eca_max"].iloc[0])

    exceed = 0
    if eca_min is not None:
        exceed += int((values < eca_min).sum())
    if eca_max is not None:
        exceed += int((values > eca_max).sum())
    skew = "simétrica" if abs(values.mean() - values.median()) <= 0.1 * (values.std(ddof=1) or 1) else (
        "asimétrica a la derecha" if values.mean() > values.median() else "asimétrica a la izquierda"
    )
    hist = [{"low": float(edges[i]), "high": float(edges[i + 1]), "count": int(counts[i])} for i in range(len(counts))]

    return {
        "variable": {
            "code": code,
            "name": sub["variable_name"].iloc[0],
            "unit": sub["unit"].iloc[0],
            "eca_min": eca_min,
            "eca_max": eca_max,
        },
        "bins": hist,
        "n": int(len(values)),
        "stats": {
            "min": float(values.min()),
            "p25": float(np.nanpercentile(values, 25)),
            "median": float(np.nanpercentile(values, 50)),
            "p75": float(np.nanpercentile(values, 75)),
            "max": float(values.max()),
            "mean": float(values.mean()),
            "sd": float(values.std(ddof=1)) if len(values) > 1 else 0.0,
            "iqr_low": low,
            "iqr_high": high,
        },
        "outliers": [
            {
                "station": row.station_code,
                "at": row.observed_at.isoformat(),
                "value": float(row.value),
            }
            for row in outliers.sort_values("value", ascending=False).head(20).itertuples()
        ],
        "outliers_total": int(len(outliers)),
        "exceedances": exceed,
        "interpretation": Interpretation(
            resumen=f"Distribución de {sub['variable_name'].iloc[0]} ({sub['unit'].iloc[0]}) con {len(values):,} valores; forma {skew}.",
            hallazgos=[
                f"Mediana {np.nanpercentile(values, 50):,.2f} {sub['unit'].iloc[0]} · media {values.mean():,.2f} · desviación {values.std(ddof=1):,.2f}.",
                f"{len(outliers)} valores fuera de 1.5 × IQR ({low:,.2f} a {high:,.2f})." if len(outliers) else "Sin valores atípicos con el criterio 1.5 × IQR.",
                f"{exceed} registros exceden el ECA." if exceed else "Ningún registro excede el ECA en el periodo.",
            ],
            significado=(
                "La forma de la distribución orienta la transformación y el tipo de modelo: la asimetría y los "
                "atípicos afectan a la media y a los algoritmos sensibles a la escala."
            ),
            limitaciones=[
                "El histograma depende del número de intervalos; se usa un conteo fijo para permitir comparaciones.",
                "Los atípicos se listan, no se eliminan: su validez depende del rango físico de la variable.",
                interp.SYNTHETIC_WARNING if float(sub["is_synthetic"].mean()) > 0 else "Sin registros sintéticos.",
            ],
        ).model_dump(),
    }
