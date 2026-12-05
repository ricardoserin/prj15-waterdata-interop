"""Normalización de unidades y fechas para las cargas (M03/M04).

Corrección FON-01: las convenciones de fecha, número y zona horaria se DECLARAN por
fuente (en el mapeo) en lugar de inferirse, y la unidad es obligatoria para las
variables cuya escala varía en órdenes de magnitud (metales y conductividad).
"""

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

# Unidades cuya escala puede variar en órdenes de magnitud (factor ×1000): metales
# (µg/L ↔ mg/L) y conductividad (mS/cm ↔ µS/cm). Si falta la unidad, el valor es
# ambiguo y debe rechazarse en lugar de asumir la canónica.
SCALE_UNITS = {"mg/l", "ug/l", "ms/cm", "us/cm"}


def normalize_unit(unit: str | None) -> str | None:
    if unit is None:
        return None
    text = str(unit).strip().lower().replace("µ", "u").replace("μ", "u")
    text = " ".join(text.split())
    return UNIT_ALIASES.get(text, text)


def requires_unit(canonical_unit: str | None) -> bool:
    """True si la variable admite unidades con factor de escala (metales, conductividad)."""
    return normalize_unit(canonical_unit) in SCALE_UNITS


def convert(value: float, unit: str | None, canonical: str | None, require_unit: bool = False) -> tuple[float | None, float | None, str]:
    """Devuelve (valor convertido, factor, motivo). Si no hay unidad y `require_unit`
    es True, rechaza la fila (no asume la canónica)."""
    if not canonical:
        return value, 1.0, "sin_unidad_canonica"
    target = normalize_unit(canonical)
    if unit is None or str(unit).strip() == "":
        if require_unit:
            return None, None, "unidad_requerida"
        return value, 1.0, "unidad_asumida"
    source = normalize_unit(unit)
    if source == target:
        return value, 1.0, "unidad_igual"
    factor = CONVERSIONS.get((source, target))
    if factor is None:
        return None, None, f"unidad_no_compatible:{unit}->{canonical}"
    return value * factor, factor, "convertida"


def parse_date(value, date_format: str = "ISO8601", timezone: str | None = None) -> datetime | None:
    """Interpreta la fecha según el formato y la zona horaria DECLARADOS por la fuente.

    - date_format="ISO8601": parseo estricto aaaa-mm-dd (rechaza meses inválidos, p. ej.
      2016-13-01, en lugar de reinterpretarlos con prioridad al día).
    - date_format="DDMMYYYY" (o "DMY"): día-mes-año (dd/mm/aaaa).
    - timezone: zona horaria de origen (p. ej. "America/Lima"); la hora local se
      convierte a UTC en lugar de asumirse ya en UTC.
    """
    if value is None or str(value).strip() == "":
        return None
    text = str(value).strip()
    try:
        if date_format == "ISO8601":
            stamp = pd.to_datetime(text, format="%Y-%m-%d", errors="coerce")
        elif date_format in ("DDMMYYYY", "DMY"):
            stamp = pd.to_datetime(text, dayfirst=True, errors="coerce")
        else:
            stamp = pd.to_datetime(text, errors="coerce")
    except Exception:  # noqa: BLE001
        return None
    if pd.isna(stamp):
        return None
    if timezone:
        stamp = stamp.tz_localize(timezone) if stamp.tzinfo is None else stamp.tz_convert(timezone)
    else:
        stamp = stamp.tz_localize(UTC) if stamp.tzinfo is None else stamp.tz_convert(UTC)
    return stamp.to_pydatetime().astimezone(UTC)


def parse_number(value, decimal_separator: str = ".", thousands_separator: str | None = None) -> float | None:
    """Interpreta el número según la configuración regional DECLARADA por la fuente.

    - decimal_separator: carácter de los decimales ("," en el formato hispano).
    - thousands_separator: separador de miles (p. ej. "." en «56.000»); se elimina.
    """
    if value is None:
        return None
    text = str(value).strip().replace(" ", "")
    if text == "":
        return None
    if thousands_separator:
        text = text.replace(thousands_separator, "")
    if decimal_separator != ".":
        text = text.replace(decimal_separator, ".")
    try:
        return float(text)
    except ValueError:
        return None
