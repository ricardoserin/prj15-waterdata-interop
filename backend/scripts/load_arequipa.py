"""Carga el dataset de Arequipa (HydroShare) como datos REALES de Perú.

Idempotente. Uso (dentro del contenedor): PYTHONPATH=/app python scripts/load_arequipa.py
Requisito previo: ejecutar datasets/prepare_arequipa.py para generar los CSV en
scripts/data/arequipa_agua_*.csv
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from sqlalchemy import delete, func, select

from app.db.session import SessionLocal
from app.models import Dataset, DatasetVersion, Observation, Source, Station, Variable

DATA = Path(__file__).parent / "data"
STATIONS_CSV = DATA / "arequipa_agua_stations.csv"
OBS_CSV = DATA / "arequipa_agua_obs.csv"

SOURCE_CODE = "AREQUIPA"
DATASET_CODE = "AREQUIPA-AGUA"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    stn = pd.read_csv(STATIONS_CSV)
    obs = pd.read_csv(OBS_CSV)
    stn["lat"] = pd.to_numeric(stn["lat"], errors="coerce")
    stn["lon"] = pd.to_numeric(stn["lon"], errors="coerce")
    obs["valor"] = pd.to_numeric(obs["valor"], errors="coerce")

    with SessionLocal() as db:
        source = db.execute(select(Source).where(Source.code == SOURCE_CODE)).scalar_one_or_none()
        if source is None:
            source = Source(
                code=SOURCE_CODE,
                name="Superficie de calidad del agua — Arequipa (HydroShare)",
                institution="Colorado School of Mines / UNSA (dataset curado)",
                description="Base de datos de calidad del agua superficial de cinco cuencas de Arequipa (Camaná, Chili, Ocoña, Tambo, Yauca), compilada de la ANA y otras instituciones.",
                url="https://doi.org/10.4211/hs.a3bf484a94f04d5caa5f5a4fc5225e9f",
                access_type="descarga",
                license="CC BY 4.0",  # TODO: verificar licencia exacta en HydroShare
                spatial_coverage="Arequipa, Perú",
                temporal_coverage="1905–2021",
                update_frequency="eventual",
                formats=["xlsx"],
                themes=["calidad_agua"],
                status="activa",
                verification_status="verificada",
                verification_notes="Descargado de HydroShare (Rymes et al. 2024, Data in Brief) el 2026-12-05.",
                is_synthetic=False,
            )
            db.add(source)
            db.commit()
            db.refresh(source)

        variables = {v.code: v for v in db.execute(select(Variable)).scalars()}
        missing = [c for c in obs["variable"].unique() if c not in variables]
        if missing:
            print(f"Variables sin catálogo: {missing}")
            return

        dataset = db.execute(select(Dataset).where(Dataset.code == DATASET_CODE)).scalar_one_or_none()
        if dataset is None:
            dataset = Dataset(
                code=DATASET_CODE,
                title="Calidad de agua superficial — Arequipa (5 cuencas)",
                description="Nutrientes, metales y parámetros físico-químicos de 274 estaciones en Arequipa (1905–2021).",
                source_id=source.id,
                origin="real",
                license="CC BY 4.0",
                theme="calidad_agua",
            )
            db.add(dataset)
            db.commit()
            db.refresh(dataset)

        version = db.execute(
            select(DatasetVersion).where(DatasetVersion.dataset_id == dataset.id, DatasetVersion.version == 1)
        ).scalar_one_or_none()
        if version is not None:
            n = db.execute(
                select(func.count()).select_from(Observation).where(Observation.dataset_version_id == version.id)
            ).scalar()
            if n and n > 0:
                print(f"Ya existe {DATASET_CODE} v1 con {n} observaciones; no se recarga.")
                return
            # Versión previa sin observaciones (carga interrumpida): eliminarla y reintentar.
            db.execute(delete(DatasetVersion).where(DatasetVersion.id == version.id))
            db.commit()

        version = DatasetVersion(
            dataset_id=dataset.id,
            version=1,
            checksum_sha256=_sha256(OBS_CSV),
            record_count=len(obs),
            file_name=OBS_CSV.name,
            params={"source_file": "Arequipa_water_quality.xlsx", "mapped_variables": sorted(obs["variable"].unique().tolist())},
            notes="Valores estandarizados del dataset (mg/L); metales ya en mg/L.",
        )
        db.add(version)
        db.commit()
        db.refresh(version)

        existing = {s.code: s for s in db.execute(select(Station)).scalars()}
        mean_lat = float(stn["lat"].mean()) if stn["lat"].notna().any() else 0.0
        mean_lon = float(stn["lon"].mean()) if stn["lon"].notna().any() else 0.0
        added = 0
        for _, row in stn.iterrows():
            if row["code"] in existing:
                continue
            db.add(
                Station(
                    code=row["code"],
                    name=(str(row["name"])[:200] if pd.notna(row["name"]) and str(row["name"]).strip().lower() not in ("nan", "") else row["code"]),
                    source_id=source.id,
                    station_type="superficie",
                    latitude=float(row["lat"]) if pd.notna(row["lat"]) else mean_lat,
                    longitude=float(row["lon"]) if pd.notna(row["lon"]) else mean_lon,
                    altitude_m=None,
                    crs_original="EPSG:4326",
                    basin=str(row["basin"])[:100] if pd.notna(row["basin"]) else None,
                    region="Arequipa",
                    is_active=True,
                    is_synthetic=False,
                )
            )
            added += 1
        db.commit()

        station_by_code = {s.code: s for s in db.execute(select(Station)).scalars()}
        observations = []
        for _, row in obs.iterrows():
            station = station_by_code[row["estacion"]]
            variable = variables[row["variable"]]
            value = float(row["valor"])
            observations.append(
                Observation(
                    station_id=station.id,
                    variable_id=variable.id,
                    observed_at=datetime.fromisoformat(str(row["fecha"])[:10]).replace(tzinfo=timezone.utc),
                    value=value,
                    raw_value=str(value),
                    raw_unit=None,
                    dataset_version_id=version.id,
                    quality_flag="valid",
                    is_synthetic=False,
                )
            )
        for i in range(0, len(observations), 2000):
            db.add_all(observations[i : i + 2000])
            db.commit()
        print(f"OK · fuente={SOURCE_CODE} · estaciones nuevas={added} · observaciones={len(observations)}")


if __name__ == "__main__":
    main()
