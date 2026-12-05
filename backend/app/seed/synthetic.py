"""Generador reproducible de observaciones SINTÉTICAS.

Propósito: que todos los módulos puedan demostrarse antes de contar con datos reales. Los valores son
plausibles para cuencas costeras del norte del Perú pero NO describen el ambiente real:

- Meteorología mensual con climatologías por régimen (costa, yunga, sierra) y dos episodios tipo
  "El Niño costero" (feb–mar 2017 y mar 2023) que elevan la lluvia en costa y yunga.
- Calidad de agua mensual por estación, controlada por dos índices de presión (minera y urbano-agrícola),
  la estacionalidad de lluvias en la sierra y un componente autorregresivo AR(1) compartido entre
  variables de la misma estación. El AR(1) hace que el valor del mes siguiente dependa parcialmente del
  actual, condición necesaria para que una tarea de predicción t+1 sea aprendible (H4).
- Faltantes: ~6 % de campañas completas y ~2 % de determinaciones individuales.

La misma semilla produce exactamente el mismo resultado (ver `checksum`).
"""

import hashlib
from dataclasses import dataclass

import numpy as np
import pandas as pd

from app.seed.catalog_data import MET_STATIONS, STATIONS

PERIOD_START, PERIOD_END = "2016-01", "2025-12"
GENERATOR_VERSION = "1.0.0"

_PRECIP_CLIM = {  # mm/mes, enero..diciembre
    "costa": [0.6, 1.0, 1.6, 0.5, 0.2, 0.3, 0.5, 0.6, 0.5, 0.4, 0.3, 0.4],
    "yunga": [40, 62, 85, 26, 5, 1, 0.5, 1, 3, 8, 11, 22],
    "sierra": [125, 150, 165, 82, 24, 6, 4, 6, 16, 48, 58, 92],
}
_ENSO = {
    ("2017-02", "costa"): 25,
    ("2017-03", "costa"): 60,
    ("2017-02", "yunga"): 3.0,
    ("2017-03", "yunga"): 4.0,
    ("2023-03", "costa"): 35,
    ("2023-03", "yunga"): 2.5,
}
_DECIMALS = {
    "PH": 2,
    "OD": 2,
    "CE": 0,
    "DBO5": 1,
    "AS": 4,
    "PB": 4,
    "CD": 5,
    "CTT": 0,
    "TURB": 1,
    "TEMP_AGUA": 1,
    "PRECIP": 1,
    "TEMP_AIRE": 1,
}


@dataclass(frozen=True)
class SyntheticBundle:
    observations: pd.DataFrame  # station_code, variable_code, observed_at (UTC), value
    random_state: int
    checksum: str
    generator_version: str = GENERATOR_VERSION


def _months() -> pd.PeriodIndex:
    return pd.period_range(PERIOD_START, PERIOD_END, freq="M")


def _timestamp(p: pd.Period) -> pd.Timestamp:
    # Campaña el día 15 a las 10:00 hora de Lima (UTC-5) → 15:00 UTC.
    return pd.Timestamp(year=p.year, month=p.month, day=15, hour=15, tz="UTC")


def _ar1(rng: np.random.Generator, n: int, phi: float = 0.6) -> np.ndarray:
    e = np.empty(n)
    e[0] = rng.standard_normal()
    s = np.sqrt(1 - phi * phi)
    for t in range(1, n):
        e[t] = phi * e[t - 1] + s * rng.standard_normal()
    return e


def _sig_round(x: np.ndarray, sig: int = 2) -> np.ndarray:
    out = np.zeros_like(x)
    nz = x > 0
    mag = np.floor(np.log10(x[nz]))
    out[nz] = np.round(x[nz] / 10 ** (mag - sig + 1)) * 10 ** (mag - sig + 1)
    return out


def _meteorology(rng: np.random.Generator, months: pd.PeriodIndex) -> tuple[list[dict], np.ndarray]:
    rows: list[dict] = []
    sierra_precip = None
    for st in MET_STATIONS:
        reg = st["regime"]
        clim = np.array([_PRECIP_CLIM[reg][p.month - 1] for p in months])
        mult = np.array([_ENSO.get((str(p), reg), 1.0) for p in months])
        precip = clim * mult * rng.gamma(2.0, 0.5, len(months))
        base_t = 26.0 - 0.0055 * st["alt"]
        amp = 3.0 if reg == "costa" else 1.5
        temp = base_t + amp * np.cos(2 * np.pi * (np.array([p.month for p in months]) - 2) / 12) + 0.5 * _ar1(rng, len(months))
        temp += np.array([2.0 if str(p) in ("2017-02", "2017-03", "2023-03") and reg == "costa" else 0.0 for p in months])
        if st["code"] == "SYN-MET-OTU":
            sierra_precip = precip.copy()
        for i, p in enumerate(months):
            if rng.random() < 0.03:
                continue
            rows.append({"station_code": st["code"], "variable_code": "PRECIP", "observed_at": _timestamp(p), "value": precip[i]})
            rows.append({"station_code": st["code"], "variable_code": "TEMP_AIRE", "observed_at": _timestamp(p), "value": temp[i]})
    assert sierra_precip is not None
    wet_dev = np.clip(sierra_precip / sierra_precip.mean() - 1.0, -1.0, 3.0)
    return rows, wet_dev


def _o2_saturation(t: np.ndarray, alt: float) -> np.ndarray:
    sat = 14.62 - 0.3898 * t + 0.006969 * t**2 - 0.00005897 * t**3
    return sat * np.exp(-alt / 8434.0)


def _water(rng: np.random.Generator, months: pd.PeriodIndex, wet_dev: np.ndarray) -> list[dict]:
    rows: list[dict] = []
    n = len(months)
    month_num = np.array([p.month for p in months])
    years = np.array([p.year + (p.month - 1) / 12 for p in months]) - 2016
    for st in STATIONS:
        m, u, alt = st["mining"], st["urban"], st["alt"]
        shared = _ar1(rng, n)
        e = {v: np.sqrt(0.7) * _ar1(rng, n) + np.sqrt(0.3) * shared for v in _DECIMALS if v not in ("PRECIP", "TEMP_AIRE")}
        temp = 24.0 - 0.0048 * alt + 1.8 * np.cos(2 * np.pi * (month_num - 2) / 12) + 0.8 * e["TEMP_AGUA"]
        ph = 7.7 - 1.7 * m + 0.15 * u - 0.25 * m * wet_dev + 0.28 * e["PH"]
        ce = (350 + 1500 * u + 600 * m) * np.exp(-0.18 * wet_dev) * np.exp(0.25 * e["CE"])
        dbo = (1.5 + 13 * u**1.5) * np.exp(0.45 * e["DBO5"]) * (1 + 0.04 * u * years)
        od = 0.95 * _o2_saturation(temp, alt) - 0.12 * dbo + 0.35 * e["OD"]
        as_ = np.exp(np.log(0.008 + 0.11 * m**2) + 0.55 * e["AS"] + 0.25 * m * wet_dev)
        pb = np.exp(np.log(0.004 + 0.06 * m**2) + 0.6 * e["PB"] + 0.3 * wet_dev)
        cd = np.exp(np.log(0.0008 + 0.011 * m**2) + 0.6 * e["CD"])
        ctt = np.exp(np.log(30 + 3500 * u**2) + 0.9 * e["CTT"] + 0.35 * wet_dev) * (1 + 0.03 * u * years)
        turb = np.exp(np.log(8 + 120 * np.clip(wet_dev, 0, None) + 15 * m) + 0.5 * e["TURB"])
        series = {
            "TEMP_AGUA": temp,
            "PH": np.clip(ph, 2.5, 10.5),
            "CE": ce,
            "DBO5": dbo,
            "OD": np.clip(od, 0.2, None),
            "AS": as_,
            "PB": pb,
            "CD": cd,
            "CTT": _sig_round(ctt),
            "TURB": turb,
        }
        start = pd.Period(st["start"], freq="M")
        for i, p in enumerate(months):
            if p < start or rng.random() < 0.06:
                continue
            ts = _timestamp(p)
            for var, values in series.items():
                if rng.random() < 0.02:
                    continue
                rows.append({"station_code": st["code"], "variable_code": var, "observed_at": ts, "value": values[i]})
    return rows


def generate(random_state: int) -> SyntheticBundle:
    rng = np.random.default_rng(random_state)
    months = _months()
    met_rows, wet_dev = _meteorology(rng, months)
    water_rows = _water(rng, months, wet_dev)
    df = pd.DataFrame(met_rows + water_rows)
    df["value"] = [round(float(v), _DECIMALS[c]) for v, c in zip(df["value"], df["variable_code"], strict=True)]
    df = df.sort_values(["station_code", "variable_code", "observed_at"], kind="mergesort").reset_index(drop=True)
    return SyntheticBundle(observations=df, random_state=random_state, checksum=checksum(df))


def checksum(df: pd.DataFrame) -> str:
    canon = df.assign(observed_at=df["observed_at"].map(lambda t: t.isoformat())).to_csv(
        index=False, float_format="%.10g", lineterminator="\n"
    )
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()
