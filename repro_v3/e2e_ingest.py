# -*- coding: utf-8 -*-
"""E2E PI1: escritura real en la base de datos y regla «ya_existe» (se ejecuta DENTRO del contenedor).

Uso (desde la raíz del repositorio, con el backend levantado):
    docker compose run --rm -v "${PWD}:/repo" -e PYTHONPATH=/repo/backend -w /repo backend python repro_v3/e2e_ingest.py

El script carga formato_A.csv (del banco sintético) con el servicio real de ingesta (escribe en la
base), comprueba las filas escritas, reintenta la carga (espera IngestDuplicate) y luego BORRA todo
lo que creó (lote, versiones, observaciones y usuario de prueba).
"""
from __future__ import annotations

import sys
import uuid

from sqlalchemy import delete, select

sys.path.insert(0, "/repo/backend")

from app.db.session import SessionLocal
from app.ingest import service
from app.models.auth import Role, User
from app.models.catalog import Dataset, DatasetVersion, Source
from app.models.ingest import IngestBatch
from app.models.observation import Observation

CSV_A = "/repo/fon08_input/formato_A.csv"
MAPPING_A = {
    "station": "estacion",
    "date": "fecha",
    "value": "valor",
    "unit": "unidad",
    "variable": "variable",
    "date_format": "ISO8601",
    "decimal_separator": ".",
}
USERNAME = f"e2e_pi1_{uuid.uuid4().hex[:8]}"


def main() -> None:
    print("=== E2E PI1: escritura real + regla ya_existe ===", flush=True)
    with SessionLocal() as db:
        # 1) usuario de prueba
        role = db.execute(select(Role).limit(1)).scalar_one()
        user = User(username=USERNAME, email=f"{USERNAME}@test.local", full_name="E2E PI1",
                    password_hash="x", role_id=role.id)
        db.add(user)
        db.commit()
        db.refresh(user)
        print(f"usuario de prueba: {user.username} (role {role.id})", flush=True)

        # 2) fuente con dataset -IMPORT (necesaria para la regla ya_existe)
        src = None
        for s in db.execute(select(Source)).scalars():
            ds = db.execute(select(Dataset).where(Dataset.code == f"{s.code}-IMPORT")).scalar_one_or_none()
            if ds is not None:
                src = s
                break
        if src is None:
            print("!! No hay fuente con dataset -IMPORT; la regla ya_existe no se podrá probar", flush=True)
            src = db.execute(select(Source).limit(1)).scalar_one()
        print(f"fuente: {src.code}", flush=True)

        content = open(CSV_A, "rb").read()
        created_versions: list[int] = []
        batch_id = None
        try:
            batch = service.run(db, user, source_code=src.code, filename="formato_A.csv",
                                content=content, mapping=MAPPING_A, notes="e2e PI1 (se limpia al final)")
            batch_id = batch.id
            print(f"lote {batch.id}: recibidas={batch.rows_received} cargadas={batch.rows_loaded} "
                  f"rechazadas={batch.rows_rejected}", flush=True)
            if batch.version_id:
                created_versions.append(batch.version_id)
                n_obs = db.execute(
                    select(Observation).where(Observation.dataset_version_id == batch.version_id)
                ).scalars()
                n_obs = len(n_obs.all()) if hasattr(n_obs, "all") else 0
                # count via select count
                from sqlalchemy import func
                n = db.execute(
                    select(func.count()).select_from(Observation).where(
                        Observation.dataset_version_id == batch.version_id)
                ).scalar_one()
                print(f"observaciones escritas en la base: {n}", flush=True)

            # 3) regla ya_existe: la misma carga debe rechazarse
            try:
                service.run(db, user, source_code=src.code, filename="formato_A.csv",
                            content=content, mapping=MAPPING_A, notes="e2e duplicado")
                print("!! ya_existe: NO rechazó la carga idéntica", flush=True)
            except service.IngestDuplicate as exc:
                print(f"ya_existe: OK -> {exc}", flush=True)
            except Exception as exc:
                print(f"ya_existe: comportamiento inesperado -> {type(exc).__name__}: {exc}", flush=True)
        finally:
            # 4) limpieza total
            db.rollback()
            if created_versions:
                db.execute(delete(Observation).where(
                    Observation.dataset_version_id.in_(created_versions)))
                db.execute(delete(DatasetVersion).where(DatasetVersion.id.in_(created_versions)))
            if batch_id:
                db.execute(delete(IngestBatch).where(IngestBatch.id == batch_id))
            db.execute(delete(User).where(User.id == user.id))
            db.commit()
            print("limpieza OK (observaciones, versiones, lote y usuario de prueba eliminados)", flush=True)
    print("=== E2E terminado ===", flush=True)


if __name__ == "__main__":
    main()
