"""Carga el dataset OEFA (calidad de agua, EAE) como datos REALES de Perú.

Idempotente. Uso: PYTHONPATH=/app python scripts/load_oefa.py
"""
from __future__ import annotations

import hashlib
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from sqlalchemy import select

from app.db.session import SessionLocal
from app.models import Dataset, DatasetVersion, Observation, Source, Station, Variable

DATA = Path(__file__).parent / "data"
STATIONS_CSV = DATA / "oefa_agua_stations.csv"
OBS_CSV = DATA / "oefa_agua_obs.csv"

SOURCE_CODE = "OEFA"
DATASET_CODE = "OEFA-AGUA-EAE"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    stn = pd.read_csv(STATIONS_CSV)
    obs = pd.read_csv(OBS_CSV)

    with SessionLocal() as db:
        source = db.execute(select(Source).where(Source.code == SOURCE_CODE)).scalar_one_or_none()
        if source is None:
            source = Source(
                code=SOURCE_CODE,
                name="Organismo de Evaluación y Fiscalización Ambiental (OEFA)",
                institution="Ministerio del Ambiente — OEFA",
                description="Resultados de monitoreo del componente ambiental agua en Evaluaciones Ambientales Tempranas (EAE).",
                url="https://www.datosabiertos.gob.pe/dataset/resultados-de-los-monitoreos-del-componente-ambiental-agua-en-las-evaluaciones-ambientales-1",
                access_type="descarga",
                license="Datos abiertos (Plataforma Nacional de Datos Abiertos)",
                spatial_coverage="Perú",
                temporal_coverage="2017–2019",
                update_frequency="eventual",
                formats=["csv"],
                themes=["calidad_agua"],
                status="activa",
                verification_status="verificada",
                verification_notes="Descargado de datosabiertos.gob.pe (OEFA) el 2026-11-15.",
                is_synthetic=False,
            )
            db.add(source)
            db.commit()
            db.refresh(source)

        variables = {v.code: v for v in db.execute(select(Variable)).scalars()}
        missing = [c for c in obs["variable"].unique() if c not in variables]
        if missing:
            print(f"Variables sin catálogo: {missing}", file=sys.stderr)
            sys.exit(1)

        dataset = db.execute(select(Dataset).where(Dataset.code == DATASET_CODE)).scalar_one_or_none()
        if dataset is None:
            dataset = Dataset(
                code=DATASET_CODE,
                title="Monitoreo de calidad de agua — Evaluaciones Ambientales Tempranas (OEFA)",
                description="Resultados físico-químicos y microbiológicos de 299 puntos en Perú (2017–2019).",
                source_id=source.id,
                origin="real",
                license="Datos abiertos",
                theme="calidad_agua",
            )
            db.add(dataset)
            db.commit()
            db.refresh(dataset)

        version = db.execute(
            select(DatasetVersion).where(DatasetVersion.dataset_id == dataset.id, DatasetVersion.version == 1)
        ).scalar_one_or_none()
        if version is not None and version.record_count > 0:
            print(f"Ya existe {DATASET_CODE} v1 con {version.record_count} registros; no se recarga.")
            return

        version = DatasetVersion(
            dataset_id=dataset.id,
            version=1,
            checksum_sha256=_sha256(OBS_CSV),
            record_count=len(obs),
            file_name=OBS_CSV.name,
            params={"source_file": "Monitoreos AGUA EVALUACION TEMPRANA.csv", "mapped_variables": sorted(obs["variable"].unique().tolist())},
            notes="Valores mapeados a variables canónicas; metales convertidos de µg/L a mg/L.",
        )
        db.add(version)
        db.commit()
        db.refresh(version)

        existing_stations = {s.code: s for s in db.execute(select(Station)).scalars()}
        mean_lat = float(stn["lat"].mean()) if stn["lat"].notna().any() else 0.0
        mean_lon = float(stn["lon"].mean()) if stn["lon"].notna().any() else 0.0
        added_stations = 0
        for _, row in stn.iterrows():
            if row["code"] in existing_stations:
                continue
            db.add(
                Station(
                    code=row["code"],
                    name=str(row["name"])[:200] if pd.notna(row["name"]) else row["code"],
                    source_id=source.id,
                    station_type="superficie",
                    latitude=float(row["lat"]) if pd.notna(row["lat"]) else mean_lat,
                    longitude=float(row["lon"]) if pd.notna(row["lon"]) else mean_lon,
                    altitude_m=float(row["altitude_m"]) if pd.notna(row["altitude_m"]) else None,
                    crs_original="EPSG:4326",
                    basin=str(row["basin"])[:100] if pd.notna(row["basin"]) else None,
                    water_body=str(row["water_body"])[:100] if pd.notna(row["water_body"]) else None,
                    region=str(row["region"])[:100] if pd.notna(row["region"]) else None,
                    is_active=True,
                    is_synthetic=False,
                )
            )
            added_stations += 1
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
                    raw_unit=str(row["unidad_origen"])[:32] if pd.notna(row["unidad_origen"]) else None,
                    dataset_version_id=version.id,
                    quality_flag="valid",
                    is_synthetic=False,
                )
            )
        for i in range(0, len(observations), 2000):
            db.add_all(observations[i : i + 2000])
            db.commit()
        print(f"OK · fuente={SOURCE_CODE} · estaciones nuevas={added_stations} · observaciones={len(observations)} · checksum={version.checksum_sha256[:12]}")


if __name__ == "__main__":
    main()
