"""Carga el subconjunto GEMStat (Croacia, BOD mensual) como datos REALES en PRJ-15.

Idempotente: si la fuente, el dataset y la versión ya existen, no duplica.
Uso (dentro del contenedor): PYTHONPATH=/app python scripts/load_gemstat.py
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
STATIONS_CSV = DATA / "gemstat_croatia_stations.csv"
OBS_CSV = DATA / "gemstat_croatia_obs.csv"

SOURCE_CODE = "GEMSTAT"
DATASET_CODE = "GEMSTAT-CRO-BOD"
VARIABLE_CODE = "DBO5"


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
                name="UNEP GEMS/Water (GEMStat)",
                institution="United Nations Environment Programme",
                description="Archivo global de calidad de agua dulce (GEMStat). Subconjunto: Croacia, BOD mensual en superficie.",
                url="https://zenodo.org/records/18459694",
                access_type="descarga",
                license="CC BY 4.0",
                spatial_coverage="Croacia",
                temporal_coverage="2013–2023",
                update_frequency="anual",
                formats=["csv"],
                themes=["calidad_agua"],
                status="activa",
                verification_status="verificada",
                verification_notes="Descargado del archivo GEMStat v3 (Zenodo, CC BY 4.0) el 2026-11-15.",
                is_synthetic=False,
            )
            db.add(source)
            db.commit()
            db.refresh(source)

        variable = db.execute(select(Variable).where(Variable.code == VARIABLE_CODE)).scalar_one_or_none()
        if variable is None:
            print("Variable DBO5 no existe; ejecute la semilla antes.", file=sys.stderr)
            sys.exit(1)

        dataset = db.execute(select(Dataset).where(Dataset.code == DATASET_CODE)).scalar_one_or_none()
        if dataset is None:
            dataset = Dataset(
                code=DATASET_CODE,
                title="BOD mensual de agua superficial — Croacia (GEMStat)",
                description="Demanda bioquímica de oxígeno (BOD/DBO5) mensual en 52 estaciones de agua superficial de Croacia.",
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
        if version is not None and version.record_count > 0:
            print(f"Ya existe {DATASET_CODE} v1 con {version.record_count} registros; no se recarga.")
            return

        checksum = _sha256(OBS_CSV)
        version = DatasetVersion(
            dataset_id=dataset.id,
            version=1,
            checksum_sha256=checksum,
            record_count=len(obs),
            file_name=OBS_CSV.name,
            params={"source_file": "Oxygen_Demand.csv", "parameter": "BOD", "country": "Croatia", "aggregation": "mensual"},
            notes="BOD mensual (media por mes y estación), superficie, calidad válida.",
        )
        db.add(version)
        db.commit()
        db.refresh(version)

        existing_stations = {s.code: s for s in db.execute(select(Station)).scalars()}
        # Altitud: rellenar nulos con la mediana para no perder estaciones en el pivot.
        alt_median = float(stn["altitude_m"].median()) if stn["altitude_m"].notna().any() else 0.0
        added_stations = 0
        for _, row in stn.iterrows():
            if row["code"] in existing_stations:
                continue
            db.add(
                Station(
                    code=row["code"],
                    name=row["name"][:200],
                    source_id=source.id,
                    station_type=row["station_type"] or "superficie",
                    latitude=float(row["lat"]),
                    longitude=float(row["lon"]),
                    altitude_m=float(row["altitude_m"]) if pd.notna(row["altitude_m"]) else alt_median,
                    crs_original="EPSG:4326",
                    basin=str(row["basin"])[:100] if pd.notna(row["basin"]) else None,
                    water_body=str(row["water_body"])[:100] if pd.notna(row["water_body"]) else None,
                    region="Croacia",
                    is_active=True,
                    is_synthetic=False,
                )
            )
            added_stations += 1
        db.commit()
        db.flush()

        station_by_code = {s.code: s for s in db.execute(select(Station)).scalars()}
        observations = []
        for _, row in obs.iterrows():
            station = station_by_code[row["estacion"]]
            value = float(row["valor"])
            observations.append(
                Observation(
                    station_id=station.id,
                    variable_id=variable.id,
                    observed_at=datetime.fromisoformat(row["fecha"]).replace(tzinfo=timezone.utc),
                    value=value,
                    raw_value=str(value),
                    raw_unit="mg/l",
                    dataset_version_id=version.id,
                    quality_flag=row["quality_flag"],
                    is_synthetic=False,
                )
            )
        for i in range(0, len(observations), 2000):
            db.add_all(observations[i : i + 2000])
            db.commit()
        print(f"OK · fuente={SOURCE_CODE} · estaciones nuevas={added_stations} · observaciones={len(observations)} · checksum={checksum[:12]}")


if __name__ == "__main__":
    main()
