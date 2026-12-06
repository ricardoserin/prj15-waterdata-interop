"""Prepara el dataset de Arequipa (HydroShare, Data in Brief 2024) como datos REALES de Perú.

Fuente: Rymes et al. (2024) Data in Brief 56: 110770 · DOI 10.4211/hs.a3bf484a94f04d5caa5f5a4fc5225e9f
"""
import glob
import unicodedata
from pathlib import Path

import pandas as pd

FOLDER = Path(r"D:\Dev\prj15-interop-ambiental\_extras\adb9d544-70cd-4cfc-9086-efc07181351e")
OUT = Path(r"D:\Dev\prj15-interop-ambiental\backend\scripts\data")
OUT.mkdir(parents=True, exist_ok=True)

# (variable canónica, patrón sobre el nombre normalizado). "=..." exige coincidencia exacta.
COLUMN_MAP = [
    ("TEMP_AGUA", "water temp"),
    ("PH", "=ph"),
    ("CE", "electrical conductivity"),
    ("OD", "do (mg/l)"),
    ("DBO5", "biochemical oxygen demand (mg/l)"),
    ("AS", "arsenic (mg/l)"),
    ("CD", "cadmium (mg/l)"),
    ("PB", "lead (mg/l)"),
    ("CTT", "thermotolerant coliform"),
]


def norm(s: str) -> str:
    s = " ".join(str(s).replace("\n", " ").split()).lower()
    s = s.replace("µ", "u").replace("μ", "u")
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")


def find_col(cols, patterns):
    norm_cols = [norm(c) for c in cols]
    for pat in patterns:
        for c, nc in zip(cols, norm_cols):
            if pat in nc:
                return c
    return None


def to_num(x):
    s = str(x).strip().replace("<", "").replace(">", "").replace(",", ".").replace(" ", "")
    return pd.to_numeric(s, errors="coerce")


def main() -> None:
    files = sorted(glob.glob(str(FOLDER / "*.xlsx")))
    obs_rows: list[tuple] = []
    station_map: dict[str, dict] = {}

    for f in files:
        xl = pd.ExcelFile(f)
        aq_sheet = next(s for s in xl.sheet_names if s.endswith("WQ Aqueous"))
        aq = pd.read_excel(f, sheet_name=aq_sheet)

        col_date = find_col(aq.columns, ["date sample collected"])
        col_station = find_col(aq.columns, ["station id code"])
        col_watershed = find_col(aq.columns, ["watershed"])
        col_lat = find_col(aq.columns, ["latitude"])
        col_lon = find_col(aq.columns, ["longitude"])
        col_body = find_col(aq.columns, ["body of water"])

        watershed = str(aq[col_watershed].dropna().iloc[0]) if col_watershed is not None else Path(f).stem.split("_")[0]

        aq_cols_norm = [norm(c) for c in aq.columns]
        col_to_var: dict[str, str] = {}
        for var, pat in COLUMN_MAP:
            if pat.startswith("="):
                exact = pat[1:]
                for c, nc in zip(aq.columns, aq_cols_norm):
                    if nc == exact:
                        col_to_var[c] = var
                        break
            else:
                for c, nc in zip(aq.columns, aq_cols_norm):
                    if pat in nc:
                        col_to_var[c] = var
                        break

        aq[col_date] = pd.to_datetime(aq[col_date], errors="coerce")
        for c in col_to_var:
            aq[c] = aq[c].map(to_num)

        for _, r in aq.iterrows():
            code = str(r[col_station]).strip()
            if not code or pd.isna(r[col_date]):
                continue
            entry = station_map.setdefault(
                code, {"code": code, "lat": None, "lon": None, "name": "", "basin": watershed, "region": "Arequipa"}
            )
            if pd.notna(r[col_lat]) and entry["lat"] is None:
                entry["lat"] = float(r[col_lat])
            if pd.notna(r[col_lon]) and entry["lon"] is None:
                entry["lon"] = float(r[col_lon])
            if pd.notna(r[col_body]) and not entry["name"]:
                entry["name"] = str(r[col_body])[:200]

            for c, var in col_to_var.items():
                v = r[c]
                if pd.notna(v):
                    obs_rows.append((code, r[col_date], var, float(v)))

    obs = pd.DataFrame(obs_rows, columns=["estacion", "fecha", "variable", "valor"])
    obs = obs.groupby(["estacion", "fecha", "variable"], as_index=False).agg(valor=("valor", "mean"))

    stn = pd.DataFrame(list(station_map.values()))
    stn = stn[["code", "name", "lat", "lon", "basin", "region"]]

    stn.to_csv(OUT / "arequipa_agua_stations.csv", index=False)
    obs.to_csv(OUT / "arequipa_agua_obs.csv", index=False)

    print("libros:", len(files))
    print("estaciones:", len(stn), "| con coordenadas:", int(stn["lat"].notna().sum()))
    print("observaciones:", len(obs))
    print("rango fechas:", obs["fecha"].min(), "a", obs["fecha"].max())
    print("por variable:", obs["variable"].value_counts().to_dict())
    # Sanity: toda observación tiene estación
    missing = set(obs["estacion"]) - set(stn["code"])
    print("estaciones huérfanas en obs:", len(missing))


if __name__ == "__main__":
    main()
