"""Prepara el dataset OEFA (calidad de agua, EAE) para cargarlo como datos REALES de Perú."""
import math
import unicodedata
from pathlib import Path

import pandas as pd

SRC = Path(r"D:\Dev\prj15-interop-ambiental\datasets\Monitoreos AGUA EVALUACION TEMPRANA.csv")
OUT = Path(r"D:\Dev\prj15-interop-ambiental\backend\scripts\data")
OUT.mkdir(parents=True, exist_ok=True)


def norm(s: str) -> str:
    s = str(s)
    for ch in ("\u00ad", "\ufffd"):
        s = s.replace(ch, "i")
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
    return s.lower().strip()


def utm_to_latlon(easting: float, northing: float, zone: int, northern: bool = False) -> tuple[float, float]:
    """UTM WGS84 → lat/lon (implementación estándar)."""
    K0 = 0.9996
    E = 0.00669438
    E2 = E * E
    E3 = E2 * E
    E_P2 = E / (1 - E)
    SQRT_E = math.sqrt(1 - E)
    _E = (1 - SQRT_E) / (1 + SQRT_E)
    _E2 = _E * _E
    _E3 = _E2 * _E
    _E4 = _E3 * _E
    _E5 = _E4 * _E
    M1 = 1 - E / 4 - 3 * E2 / 64 - 5 * E3 / 256
    M2 = 3 * E / 8 + 3 * E2 / 32 + 45 * E3 / 1024
    M3 = 15 * E2 / 256 + 45 * E3 / 1024
    M4 = 35 * E3 / 3072
    P2 = 3 / 2 * _E - 27 / 32 * _E3 + 269 / 512 * _E5
    P3 = 21 / 16 * _E2 - 55 / 32 * _E4
    P4 = 151 / 96 * _E3 - 417 / 128 * _E5
    P5 = 1097 / 512 * _E4
    R = 6378137.0
    x = easting - 500000.0
    y = northing if northern else northing - 10000000.0
    m = y / K0
    mu = m / (R * M1)
    p_rad = mu + P2 * math.sin(2 * mu) + P3 * math.sin(4 * mu) + P4 * math.sin(6 * mu) + P5 * math.sin(8 * mu)
    p_sin = math.sin(p_rad)
    p_sin2 = p_sin * p_sin
    p_cos = math.cos(p_rad)
    p_tan = p_sin / p_cos
    p_tan2 = p_tan * p_tan
    p_tan4 = p_tan2 * p_tan2
    ep_sin = 1 - E * p_sin2
    ep_sin_sqrt = math.sqrt(ep_sin)
    n_ = R / ep_sin_sqrt
    r_ = (1 - E) / ep_sin
    c = _E * p_cos * p_cos
    c2 = c * c
    d = x * ep_sin_sqrt / R
    dd = d * d
    d2 = dd
    d3 = d2 * d
    d4 = d3 * d
    d5 = d4 * d
    d6 = d5 * d
    lat = (p_rad - (p_tan / r_) * (d2 / 2 - d4 / 24 * (5 + 3 * p_tan2 + 10 * c - 4 * c2 - 9 * E_P2) + d6 / 720 * (61 + 90 * p_tan2 + 298 * c + 45 * p_tan4 - 252 * E_P2 - 3 * c2))) * (180 / math.pi)
    lon = (d - d3 / 6 * (1 + 2 * p_tan2 + c) + d5 / 120 * (5 - 2 * c + 28 * p_tan2 - 3 * c2 + 8 * E_P2 + 24 * p_tan4)) / p_cos * (180 / math.pi)
    lon += (zone - 1) * 6 - 180 + 3
    return lat, lon


# Mapeo parámetro (normalizado) → (variable, factor a mg/L cuando aplica).
PARAM_MAP = [
    ("demanda bioquimica", "DBO5", 1.0),
    ("oxigeno disuelto", "OD", 1.0),
    ("potencial de hidrogeno", "PH", 1.0),
    ("conductividad", "CE", 1.0),
    ("temperatura", "TEMP_AGUA", 1.0),
    ("coliformes termotolerantes", "CTT", 1.0),
    ("turbiedad", "TURB", 1.0),
    ("turbidez", "TURB", 1.0),
    ("arsenico", "AS", 0.001),
    ("cadmio", "CD", 0.001),
    ("plomo", "PB", 0.001),
]


def map_param(name: str):
    n = norm(name)
    if "disuelto" in n and "oxigeno" not in n:
        return None, None  # para metales se conserva solo el total
    for key, var, factor in PARAM_MAP:
        if key in n:
            return var, factor
    return None, None


def main() -> None:
    df = pd.read_csv(SRC, low_memory=False, encoding="utf-8-sig")
    df["FECHA_MUESTRA"] = pd.to_datetime(df["FECHA_MUESTRA"], errors="coerce")

    # Valor: primera columna no nula entre las columnas de grupo (posición 19..28).
    val_cols = list(df.columns[19:29])
    values = df[val_cols].bfill(axis=1).iloc[:, 0]
    values = pd.to_numeric(values, errors="coerce")
    df["_value"] = values

    # Coordenadas por punto (rellenar nulos con el valor del punto).
    coord = df.groupby("NOMBRE_PUNTO")[["ESTE", "NORTE", "ALTITUD", "ZONA"]].first().reset_index()
    df = df.merge(coord.rename(columns={"ESTE": "_e", "NORTE": "_n", "ALTITUD": "_alt", "ZONA": "_z"}), on="NOMBRE_PUNTO", how="left")

    # Mapeo de parámetros.
    rows = []
    for _, r in df.iterrows():
        var, factor = map_param(r["PARAMETRO"])
        if var is None or pd.isna(r["_value"]):
            continue
        rows.append((r["NOMBRE_PUNTO"], r["FECHA_MUESTRA"], var, float(r["_value"]) * factor, r["UNIDAD_MEDIDA"]))
    obs = pd.DataFrame(rows, columns=["punto", "fecha", "variable", "valor", "unidad_origen"])

    # Estaciones únicas con lat/lon convertidas.
    points = df[["NOMBRE_PUNTO", "_e", "_n", "_z", "_alt", "NOMBRE_EVALUACION", "PROCEDENCIA_MUESTRA", "PROCEDENCIA_ESPECIFICA_MUESTRA"]].drop_duplicates("NOMBRE_PUNTO")
    stations = []
    for i, (_, p) in enumerate(points.iterrows(), start=1):
        code = f"OEFA-P-{i:04d}"
        lat = lon = None
        if pd.notna(p["_e"]) and pd.notna(p["_n"]) and pd.notna(p["_z"]):
            try:
                lat, lon = utm_to_latlon(float(p["_e"]), float(p["_n"]), int(p["_z"]), northern=False)
            except Exception:
                lat = lon = None
        stations.append(
            {
                "code": code,
                "name": str(p["NOMBRE_PUNTO"])[:200],
                "lat": round(lat, 6) if lat is not None else None,
                "lon": round(lon, 6) if lon is not None else None,
                "altitude_m": float(p["_alt"]) if pd.notna(p["_alt"]) else None,
                "basin": str(p["PROCEDENCIA_MUESTRA"])[:100] if pd.notna(p["PROCEDENCIA_MUESTRA"]) else None,
                "water_body": str(p["PROCEDENCIA_ESPECIFICA_MUESTRA"])[:100] if pd.notna(p["PROCEDENCIA_ESPECIFICA_MUESTRA"]) else None,
                "region": str(p["NOMBRE_EVALUACION"])[:100] if pd.notna(p["NOMBRE_EVALUACION"]) else None,
            }
        )
    stn = pd.DataFrame(stations)
    code_map = {p["name"]: p["code"] for p in stations}
    obs["estacion"] = obs["punto"].map(code_map)

    obs = obs[["estacion", "fecha", "variable", "valor", "unidad_origen"]].sort_values(["estacion", "fecha", "variable"])
    # Deduplicar medidas repetidas (misma estación + fecha + variable) con la media.
    obs = obs.groupby(["estacion", "fecha", "variable"], as_index=False).agg(
        valor=("valor", "mean"), unidad_origen=("unidad_origen", "first")
    )
    stn = stn[["code", "name", "lat", "lon", "altitude_m", "basin", "water_body", "region"]]

    stn.to_csv(OUT / "oefa_agua_stations.csv", index=False)
    obs.to_csv(OUT / "oefa_agua_obs.csv", index=False)

    print("estaciones:", len(stn), "con coordenadas:", int(stn["lat"].notna().sum()))
    print("observaciones mapeadas:", len(obs), "->", OUT / "oefa_agua_obs.csv")
    print("rango fechas:", obs["fecha"].min(), "a", obs["fecha"].max())
    print("por variable:", obs["variable"].value_counts().to_dict())
    if stn["lat"].notna().any():
        print("lat rango:", round(stn["lat"].min(), 3), "a", round(stn["lat"].max(), 3), "| lon rango:", round(stn["lon"].min(), 3), "a", round(stn["lon"].max(), 3))


if __name__ == "__main__":
    main()
