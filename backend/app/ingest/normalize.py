"""Normalización de unidades y fechas para las cargas (M03/M04)."""

from __future__ import annotations

from datetime import UTC, datetime

import pandas as pd

# Se comparan en minúsculas, sin espacios dobles y con µ convertida a u.
UNIT_ALIASES = {
    "mg/l": "mg/l",
    "mg/l ": "mg/l",
    "ug/l": "ug/l",
    "µg/l": "ug/l",
    "microg/l": "ug/l",
    "ntu": "unt",
    "unt": "unt",
    "us/cm": "us/cm",
    "µs/cm": "us/cm",
    "ms/cm": "ms/cm",
    "unidad de ph": "unidad de ph",
    "ph": "unidad de ph",
    "nmp/100 ml": "nmp/100 ml",
    "nmp/100ml": "nmp/100 ml",
    "nmp/100 ml.": "nmp/100 ml",
    "°c": "°c",
    "c": "°c",
    "grados c": "°c",
    "mm": "mm",
    "m": "m",
    "m3/s": "m3/s",
}

CONVERSIONS: dict[tuple[str, str], float] = {
    ("ug/l", "mg/l"): 0.001,
    ("mg/l", "ug/l"): 1000.0,
    ("ms/cm", "us/cm"): 1000.0,
    ("us/cm", "ms/cm"): 0.001,
}


def normalize_unit(unit: str | None) -> str | None:
    if unit is None:
        return None
    text = str(unit).strip().lower().replace("µ", "u").replace("μ", "u")
    text = " ".join(text.split())
    return UNIT_ALIASES.get(text, text)


def convert(value: float, unit: str | None, canonical: str | None) -> tuple[float | None, float | None, str]:
    """Devuelve (valor convertido, factor, motivo). Si no hay unidad, asume la canónica."""
    if not canonical:
        return value, 1.0, "sin_unidad_canonica"
    target = normalize_unit(canonical)
    if unit is None or str(unit).strip() == "":
        return value, 1.0, "unidad_asumida"
    source = normalize_unit(unit)
    if source == target:
        return value, 1.0, "unidad_igual"
    factor = CONVERSIONS.get((source, target))
    if factor is None:
        return None, None, f"unidad_no_compatible:{unit}->{canonical}"
    return value * factor, factor, "convertida"


def parse_date(value) -> datetime | None:
    if value is None or str(value).strip() == "":
        return None
    try:
        stamp = pd.to_datetime(str(value).strip(), dayfirst=True, errors="coerce", utc=True)
    except Exception:  # noqa: BLE001
        return None
    if pd.isna(stamp):
        return None
    return stamp.to_pydatetime().astimezone(UTC)


def parse_number(value) -> float | None:
    if value is None:
        return None
    text = str(value).strip().replace(" ", "")
    if text == "":
        return None
    if "," in text and "." in text:
        text = text.replace(".", "").replace(",", ".") if text.rfind(",") > text.rfind(".") else text.replace(",", "")
    else:
        text = text.replace(",", ".")
    try:
        return float(text)
    except ValueError:
        return None
