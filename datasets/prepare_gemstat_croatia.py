"""Prepara el subconjunto de Croacia (BOD mensual) del archivo GEMStat para cargarlo en PRJ-15."""
import hashlib
from pathlib import Path

import pandas as pd

BASE = Path(r"D:\Dev\prj15-interop-ambiental\datasets\GFQA_v3")
OUT = Path(r"D:\Dev\prj15-interop-ambiental\backend\scripts\data")
OUT.mkdir(parents=True, exist_ok=True)

stations = pd.read_csv(BASE / "GEMStat_station_metadata.csv", low_memory=False, encoding="latin-1")
od = pd.read_csv(BASE / "Oxygen_Demand.csv", low_memory=False, encoding="latin-1")

# BOD, Croacia, superficie (profundidad 0 o sin dato), valor numérico válido.
bod = od[od["Parameter Code"] == "BOD"].copy()
bod["Value"] = pd.to_numeric(bod["Value"], errors="coerce")
bod = bod[bod["Value"].notna() & (bod["Value"] > 0)]
bod = bod[bod["Depth"].fillna(0) == 0]
bod["Sample Date"] = pd.to_datetime(bod["Sample Date"], errors="coerce")
bod = bod[bod["Sample Date"].notna()]

croatia = stations[stations["Country Name"].astype(str).str.strip() == "Croatia"].copy()
bod = bod.merge(croatia, on="GEMS Station Number", how="inner")

# Mapeo de calidad a la bandera del proyecto.
quality_map = {
    "Good": "valid",
    "Fair": "valid",
    "Unknown": "unchecked",
    "Pending review": "suspect",
    "Estimated": "suspect",
    "Suspect": "suspect",
    "Contamination": "invalid",
}
bod["quality_flag"] = bod["Data Quality"].map(quality_map).fillna("unchecked")
bod = bod[bod["quality_flag"] != "invalid"]

# Agregación mensual por estación (media del mes).
bod["month"] = bod["Sample Date"].dt.to_period("M")
monthly = (
    bod.groupby(["GEMS Station Number", "month"], as_index=False)
    .agg(value=("Value", "mean"), n=("Value", "size"))
)
monthly["fecha"] = monthly["month"].dt.to_timestamp()

# Códigos de estación estables.
num_map = {n: f"GEM-CRO-{str(n).strip()}" for n in monthly["GEMS Station Number"].unique()}
monthly["estacion"] = monthly["GEMS Station Number"].map(num_map)

# Estaciones únicas con su metadata.
cols = {
    "GEMS Station Number": "num",
    "Station Identifier": "name",
    "Latitude": "lat",
    "Longitude": "lon",
    "Elevation": "altitude_m",
    "Main Basin": "basin",
    "Water Body Name": "water_body",
}
stn = croatia[list(cols)].rename(columns=cols).copy()
stn["code"] = stn["num"].map(num_map)
stn["name"] = stn["name"].fillna("").astype(str).str[:200]
stn["name"] = stn.apply(lambda r: r["name"] if r["name"] else r["code"], axis=1)
stn["station_type"] = "superficie"
stn = stn[["code", "name", "lat", "lon", "altitude_m", "basin", "water_body", "station_type"]]
stn = stn[stn["code"].isin(monthly["estacion"].unique())].drop_duplicates("code")

# Observaciones: estacion, fecha, valor, unidad.
obs = monthly[["estacion", "fecha", "value"]].copy()
obs["valor"] = obs["value"].round(4)
obs["unidad"] = "mg/l"
obs["quality_flag"] = "valid"
obs = obs[["estacion", "fecha", "valor", "unidad", "quality_flag"]].sort_values(["estacion", "fecha"])

stn_path = OUT / "gemstat_croatia_stations.csv"
obs_path = OUT / "gemstat_croatia_obs.csv"
stn.to_csv(stn_path, index=False)
obs.to_csv(obs_path, index=False)

print("estaciones:", len(stn), "->", stn_path)
print("observaciones mensuales:", len(obs), "->", obs_path)
print("rango fechas:", obs["fecha"].min().date(), "a", obs["fecha"].max().date())
print("valores BOD (mg/l):", obs["valor"].describe()[["mean", "50%", "75%", "90%", "95%", "max"]].round(2).to_dict())
print("distribucion por calidad:", obs["quality_flag"].value_counts().to_dict())
print("sha256 obs:", hashlib.sha256(obs_path.read_bytes()).hexdigest())
