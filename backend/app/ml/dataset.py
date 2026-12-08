"""Construcción del conjunto de modelado para H4.

Tarea: predecir si la medición de DBO5 del **siguiente** monitoreo de una estación excederá el ECA
(15 mg/L, DS N.° 004-2017-MINAM, categoría 3 D1). Los atributos solo usan información hasta t:
rezagos, media móvil, variables contemporáneas, estacionalidad y altitud de la estación.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Observation, Source, Station, Variable

TARGET = "DBO5"
# Umbral por defecto: ECA Perú categoría 3 (DS 004-2017-MINAM). Es configurable por llamada
# (build(threshold=...)) para datasets públicos con otros umbrales (p. ej. BOD superficial 5 mg/l).
ECA_DBO5 = 15.0


@dataclass
class Dataset:
    X: pd.DataFrame
    y: pd.Series
    groups: pd.Series
    dates: pd.Series
    target_dates: pd.Series | None = None
    meta: dict = field(default_factory=dict)

    def split(self, cutoff: datetime) -> tuple["Dataset", "Dataset"]:
        train = self.dates < cutoff
        test = ~train
        return (
            Dataset(self.X[train], self.y[train], self.groups[train], self.dates[train],
                    self.target_dates[train] if self.target_dates is not None else None, self.meta),
            Dataset(self.X[test], self.y[test], self.groups[test], self.dates[test],
                    self.target_dates[test] if self.target_dates is not None else None, self.meta),
        )

    def _subset(self, mask) -> "Dataset":
        return Dataset(
            X=self.X[mask].reset_index(drop=True),
            y=self.y[mask].reset_index(drop=True),
            groups=self.groups[mask].reset_index(drop=True),
            dates=self.dates[mask].reset_index(drop=True),
            target_dates=self.target_dates[mask].reset_index(drop=True) if self.target_dates is not None else None,
            meta=self.meta,
        )

    def split_train_val_test(
        self, train_frac: float = 0.70, val_frac: float = 0.15
    ) -> tuple["Dataset", "Dataset", "Dataset"]:
        """Partición cronológica 70/15/15 por bloques mensuales, sin fuga temporal.

        El orden cronológico se respeta a nivel de mes: entrenamiento con los meses más
        antiguos, validación con los intermedios y prueba con los más recientes, de modo que
        ninguna información futura interviene en el entrenamiento y el conjunto de prueba
        queda completamente aislado.
        """
        months = np.sort(self.dates.unique())
        n = len(months)
        if n < 3:
            raise ValueError("La partición 70/15/15 requiere al menos tres meses distintos.")
        n_train = max(1, int(round(n * train_frac)))
        n_val = max(1, int(round(n * val_frac)))
        if n_train + n_val >= n:
            n_train = max(1, n - 2)
            n_val = 1
        train_end = months[n_train - 1]
        val_end = months[n_train + n_val - 1]
        train_mask = self.dates <= train_end
        val_mask = (self.dates > train_end) & (self.dates <= val_end)
        test_mask = self.dates > val_end
        return self._subset(train_mask), self._subset(val_mask), self._subset(test_mask)

    def __len__(self) -> int:
        return int(len(self.X))

    @property
    def hash(self) -> str:
        payload = pd.concat([self.X, self.y.rename("__y__")], axis=1).round(6)
        return hashlib.sha256(payload.to_csv(index=False).encode("utf-8")).hexdigest()


def split_summary(frame: Dataset) -> dict:
    """Resumen de la partición cronológica 70/15/15 (entrenamiento / validación / prueba)."""
    train, val, test = frame.split_train_val_test()

    def stats(ds: Dataset) -> dict:
        return {"rows": int(len(ds.X)), "positives": int(ds.y.sum()), "stations": int(ds.groups.nunique())}

    return {
        "method": "cronológica 70/15/15",
        "note": "Partición por bloques mensuales: la validación (15 %) selecciona el modelo y la prueba (15 %) se evalúa una sola vez.",
        "train": stats(train),
        "val": stats(val),
        "test": stats(test),
    }


def build(
    db: Session,
    origin: str = "all",
    horizon_max: int = 2,
    min_non_null: float = 0.35,
    threshold: float | None = None,
    source: str | None = None,
    split_cutoff: datetime | None = None,
) -> Dataset:
    """Construye el conjunto de modelado.

    Si se proporciona ``split_cutoff``, el protocolo «limpio» (corrección FON-01) se activa:
    - se excluyen del conjunto las filas cuyo mes de origen es anterior al corte pero cuya
      etiqueta (siguiente visita) cae en el período de prueba;
    - el filtro de disponibilidad (≥ min_non_null) y la imputación de la altitud se calculan
      únicamente con las filas de entrenamiento (origen y etiqueta anteriores al corte).
    """
    if threshold is None:
        var = db.execute(select(Variable).where(Variable.code == TARGET)).scalar_one_or_none()
        threshold = float(var.eca_max) if var is not None and var.eca_max else ECA_DBO5
    stmt = (
        select(
            Observation.station_id,
            Station.code.label("station_code"),
            Station.altitude_m,
            Observation.observed_at,
            Variable.code.label("variable_code"),
            Observation.value,
        )
        .join(Station, Observation.station_id == Station.id)
        .join(Variable, Observation.variable_id == Variable.id)
        .join(Source, Station.source_id == Source.id)
        .where(Observation.value.is_not(None))
    )
    if source:
        stmt = stmt.where(Source.code == source)
    if origin != "all":
        stmt = stmt.where(Observation.is_synthetic.is_(origin == "synthetic"))
    rows = db.execute(stmt).all()
    if not rows:
        raise ValueError("No hay observaciones para construir el conjunto de modelado.")

    df = pd.DataFrame(rows, columns=["station_id", "station_code", "altitude_m", "observed_at", "variable_code", "value"])
    # La altitud no puede quedar nula: pivot_table descarta índices con NaN y se perderían estaciones.
    if df["altitude_m"].notna().any():
        df["altitude_m"] = df["altitude_m"].fillna(df["altitude_m"].median())
    else:
        df["altitude_m"] = 0.0
    df["month"] = df["observed_at"].dt.to_period("M").dt.to_timestamp()

    pivot = (
        df.pivot_table(
            index=["station_id", "station_code", "altitude_m", "month"],
            columns="variable_code",
            values="value",
            aggfunc="mean",
        )
        .reset_index()
        .sort_values(["station_code", "month"])
    )
    if TARGET not in pivot.columns:
        raise ValueError(f"La variable objetivo {TARGET} no está presente en los datos.")

    features: list[str] = []
    frames = []
    for _, group in pivot.groupby("station_code", sort=True):
        g = group.sort_values("month").copy()
        current = g[TARGET]
        g["target_value"] = current.shift(-1)
        g["next_month"] = g["month"].shift(-1)
        g["horizon"] = (g["next_month"].dt.year - g["month"].dt.year) * 12 + (g["next_month"].dt.month - g["month"].dt.month)
        g["lag1"] = current.shift(1)
        g["lag2"] = current.shift(2)
        g["roll3"] = current.rolling(3, min_periods=2).mean()
        g["history"] = np.arange(1, len(g) + 1)
        frames.append(g)

    data = pd.concat(frames, ignore_index=True)
    data = data[(data["horizon"] >= 1) & (data["horizon"] <= horizon_max)]
    data["y"] = (data["target_value"] > threshold).astype(int)

    base_features = [TARGET, "lag1", "lag2", "roll3", "history"]

    fit_mask = None
    if split_cutoff is not None:
        cutoff = pd.Timestamp(split_cutoff)
        # purga: origen < corte y etiqueta >= corte
        keep = (data["month"] >= cutoff) | (data["next_month"] < cutoff)
        fit_mask = (data["month"] < cutoff) & (data["next_month"] < cutoff)
        data = data[keep].copy()
        fit_mask = fit_mask.loc[data.index]

    others = [
        c
        for c in pivot.columns
        if c not in (TARGET, "station_id", "station_code", "altitude_m", "month", "target_value", "next_month", "horizon", "y")
        and c not in base_features
        and (data[c].notna().mean() >= min_non_null if fit_mask is None
             else data.loc[fit_mask, c].notna().mean() >= min_non_null)
    ]
    features = base_features + others + ["month_sin", "month_cos", "altitude_m"]

    data = data.dropna(subset=[TARGET, "target_value"]).copy()
    data["month_sin"] = np.sin(2 * np.pi * data["month"].dt.month / 12)
    data["month_cos"] = np.cos(2 * np.pi * data["month"].dt.month / 12)
    if fit_mask is not None:
        fit_mask = fit_mask.loc[data.index]
        alt_med = data.loc[fit_mask, "altitude_m"].median() if fit_mask.any() else data["altitude_m"].median()
    else:
        alt_med = data["altitude_m"].median()
    data["altitude_m"] = data["altitude_m"].fillna(alt_med)

    X = data[features].astype(float)
    y = data["y"].astype(int)
    groups = data["station_code"]
    dates = data["month"]
    target_dates = data["next_month"]

    meta = {
        "task": "excedencia futura de DBO5 sobre el umbral",
        "target": TARGET,
        "threshold": float(threshold),
        "horizon_max_months": horizon_max,
        "origin": origin,
        "source": source,
        "features": features,
        "n_rows": int(len(X)),
        "n_positives": int(y.sum()),
        "positive_rate": float(y.mean()),
        "stations": int(groups.nunique()),
        "period": [dates.min().isoformat(), dates.max().isoformat()],
        "excluded_features": [c for c in pivot.columns if c not in features and c not in ("station_id", "station_code", "month")],
        "split_cutoff": split_cutoff.isoformat() if split_cutoff is not None else None,
    }
    return Dataset(X=X, y=y, groups=groups, dates=dates, target_dates=target_dates, meta=meta)
