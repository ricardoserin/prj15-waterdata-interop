"""Prepara el dataset de Arequipa (HydroShare, Data in Brief 2024) como datos REALES de Perú.

Fuente: Rymes et al. (2024) "Surface water quality database for five watersheds in the
Arequipa region of Southern Peru". Data in Brief 56: 110770.
Dataset: https://doi.org/10.4211/hs.a3bf484a94f04d5caa5f5a4fc5225e9f

TEMPLATE — ajusta SRC y los nombres de columna (COL_*) según el libro de Excel que
descargues de HydroShare. El dataset ya incluye el valor estandarizado (mg/L).
"""
import unicodedata
from pathlib import Path

import pandas as pd

# TODO: ruta del Excel descargado de HydroShare.
SRC = Path(r"D:\Dev\prj15-interop-ambiental\datasets\Arequipa_water_quality.xlsx")
OUT = Path(r"D:\Dev\prj15-interop-ambiental\backend\scripts\data")
OUT.mkdir(parents=True, exist_ok=True)

# TODO: nombres de columna reales (pestaña "Water Quality Aqueous").
SHEET_AQ = "Water Quality Aqueous"
COL_STATION = "Station"        # código o descripción de la estación
COL_DATE = "Date"              # fecha de muestreo
COL_PARAM = "Analyte"          # nombre del analito
COL_VALUE = "Standard Value"   # valor estandarizado (mg/L); usa "Value" si no existe
COL_UNIT = "Unit"              # unidad reportada

# TODO: nombres de columna reales (pestaña "Stations").
SHEET_STN = "Stations"
COL_STN_CODE = "Station ID"
COL_STN_NAME = "Station Name"
COL_LAT = "Latitude"
COL_LON = "Longitude"
COL_ALT = "Altitude"
COL_BASIN = "Watershed"

# Mapeo analito (nombre normalizado, inglés/español) → variable canónica.
PARAM_MAP = [
    ("arsenic", "AS"), ("arsenico", "AS"),
    ("cadmium", "CD"), ("cadmio", "CD"),
    ("lead", "PB"), ("plomo", "PB"),
    ("biochemical oxygen demand", "DBO5"), ("bod", "DBO5"), ("demanda bioquimica", "DBO5"),
    ("dissolved oxygen", "OD"), ("oxigeno disuelto", "OD"),
    ("potencial de hidrogeno", "PH"), (" ph", "PH"),
    ("conduct", "CE"), ("conductividad", "CE"),
    ("temperature", "TEMP_AGUA"), ("temperatura", "TEMP_AGUA"),
    ("coliform", "CTT"), ("coliformes", "CTT"),
    ("turbidity", "TURB"), ("turbidez", "TURB"), ("turbiedad", "TURB"),
]


def norm(s: str) -> str:
    s = str(s)
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
    return " " + s.lower().strip()


def map_param(name: str) -> str | None:
    n = norm(name)
    for key, var in PARAM_MAP:
        if key in n:
            return var
    return None


def main() -> None:
    df = pd.read_excel(SRC, sheet_name=SHEET_AQ)
    stations_df = pd.read_excel(SRC, sheet_name=SHEET_STN)

    df[COL_DATE] = pd.to_datetime(df[COL_DATE], errors="coerce")
    # El dataset usa coma decimal originalmente; por si acaso, normalizamos a punto.
    df["_value"] = pd.to_numeric(df[COL_VALUE].astype(str).str.replace(",", "."), errors="coerce")

    rows = []
    for _, r in df.iterrows():
        var = map_param(r[COL_PARAM])
        if var is None or pd.isna(r["_value"]):
            continue
        rows.append((str(r[COL_STATION]).strip(), r[COL_DATE], var, float(r["_value"]), str(r[COL_UNIT])))
    obs = pd.DataFrame(rows, columns=["estacion", "fecha", "variable", "valor", "unidad_origen"])
    obs = obs.groupby(["estacion", "fecha", "variable"], as_index=False).agg(
        valor=("valor", "mean"), unidad_origen=("unidad_origen", "first")
    )

    stn = stations_df[[COL_STN_CODE, COL_STN_NAME, COL_LAT, COL_LON, COL_ALT, COL_BASIN]].rename(
        columns={
            COL_STN_CODE: "code", COL_STN_NAME: "name", COL_LAT: "lat", COL_LON: "lon",
            COL_ALT: "altitude_m", COL_BASIN: "basin",
        }
    )
    stn["code"] = stn["code"].astype(str).str.strip()

    stn.to_csv(OUT / "arequipa_agua_stations.csv", index=False)
    obs.to_csv(OUT / "arequipa_agua_obs.csv", index=False)

    print("estaciones:", len(stn), "con coordenadas:", int(stn["lat"].notna().sum()))
    print("observaciones mapeadas:", len(obs))
    print("por variable:", obs["variable"].value_counts().to_dict())


if __name__ == "__main__":
    main()
