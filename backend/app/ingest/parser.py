"""Lectura de archivos de carga (M03): CSV, XLSX, JSON, GeoJSON y Parquet."""

from __future__ import annotations

import io
import json

import pandas as pd

MAX_BYTES = 10 * 1024 * 1024
MAX_ROWS = 50_000
SUPPORTED = ("csv", "txt", "xlsx", "json", "geojson", "parquet")


class ParseError(ValueError):
    pass


def _read_csv(content: bytes) -> pd.DataFrame:
    last: Exception | None = None
    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            text = content.decode(encoding)
        except UnicodeDecodeError as exc:
            last = exc
            continue
        try:
            return pd.read_csv(io.StringIO(text), sep=None, engine="python", dtype=str, keep_default_na=False)
        except Exception as exc:  # noqa: BLE001
            last = exc
    raise ParseError(f"No se pudo leer el CSV: {last}")


def _read_xlsx(content: bytes) -> pd.DataFrame:
    try:
        return pd.read_excel(io.BytesIO(content), dtype=str, keep_default_na=False)
    except Exception as exc:  # noqa: BLE001
        raise ParseError(f"No se pudo leer el Excel: {exc}") from exc


def _read_parquet(content: bytes) -> pd.DataFrame:
    try:
        return pd.read_parquet(io.BytesIO(content)).astype(str)
    except Exception as exc:  # noqa: BLE001
        raise ParseError(f"No se pudo leer el Parquet: {exc}") from exc


def _read_json(content: bytes) -> pd.DataFrame:
    try:
        payload = json.loads(content.decode("utf-8-sig"))
    except Exception as exc:  # noqa: BLE001
        raise ParseError(f"JSON inválido: {exc}") from exc

    if isinstance(payload, dict) and payload.get("type") == "FeatureCollection":
        rows = []
        for feature in payload.get("features", []):
            props = dict(feature.get("properties") or {})
            geometry = feature.get("geometry") or {}
            coords = geometry.get("coordinates")
            if isinstance(coords, (list, tuple)) and len(coords) >= 2:
                props.setdefault("_lon", coords[0])
                props.setdefault("_lat", coords[1])
            rows.append(props)
        return pd.DataFrame(rows).astype(str)

    if isinstance(payload, dict):
        for key in ("data", "rows", "records", "items"):
            if isinstance(payload.get(key), list):
                payload = payload[key]
                break
    if not isinstance(payload, list):
        raise ParseError("El JSON debe ser una lista de registros o un FeatureCollection GeoJSON.")
    return pd.json_normalize(payload).astype(str)


def parse(content: bytes, filename: str) -> tuple[pd.DataFrame, str]:
    if not content:
        raise ParseError("El archivo está vacío.")
    if len(content) > MAX_BYTES:
        raise ParseError(f"El archivo supera el límite de {MAX_BYTES // (1024 * 1024)} MB.")
    ext = (filename.rsplit(".", 1)[-1] if "." in filename else "").lower()
    if ext not in SUPPORTED:
        raise ParseError(f"Formato no soportado ({ext or 'sin extensión'}). Use CSV, XLSX, JSON, GeoJSON o Parquet.")

    if ext in ("csv", "txt"):
        frame = _read_csv(content)
    elif ext == "xlsx":
        frame = _read_xlsx(content)
    elif ext == "parquet":
        frame = _read_parquet(content)
    else:
        frame = _read_json(content)
    frame.columns = [str(c).strip() for c in frame.columns]
    if frame.empty:
        raise ParseError("El archivo no contiene filas.")
    if len(frame) > MAX_ROWS:
        raise ParseError(f"El archivo supera el límite de {MAX_ROWS:,} filas.")
    return frame, ("geojson" if ext == "geojson" else ext)
