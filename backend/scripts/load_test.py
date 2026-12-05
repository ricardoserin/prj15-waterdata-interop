"""Prueba de carga (H6): inserta 100 000 observaciones temporales, mide y limpia.

Uso: docker compose exec backend python scripts/load_test.py [filas]
El script deja la base como estaba: elimina sus propias observaciones al terminar.
"""

from __future__ import annotations

import statistics
import sys
import time

from sqlalchemy import func, select, text

from app.db.session import SessionLocal
from app.models import Dataset, DatasetVersion, Observation, Source, Station, Variable
from app.services import dashboard as dash
from app.services import eda as eda_svc

ROWS = int(sys.argv[1]) if len(sys.argv) > 1 else 100_000


def measure(fn, repeats: int = 5) -> tuple[float, float]:
    times = []
    for _ in range(repeats):
        started = time.perf_counter()
        fn()
        times.append((time.perf_counter() - started) * 1000)
    times.sort()
    return statistics.median(times), times[min(len(times) - 1, int(len(times) * 0.95))]


def main() -> None:
    with SessionLocal() as db:
        before = db.execute(select(func.count(Observation.id))).scalar_one()
        source = db.execute(select(Source).order_by(Source.code)).scalars().first()
        dataset = Dataset(
            code=f"LOAD-TEST-{int(time.time())}",
            title="Prueba de carga",
            description="Conjunto temporal para medir rendimiento; se elimina al terminar.",
            source_id=source.id,
            origin="synthetic",
            license="uso interno",
            theme="calidad_agua",
        )
        db.add(dataset)
        db.flush()
        version = DatasetVersion(
            dataset_id=dataset.id,
            version=1,
            checksum_sha256="load-test",
            record_count=ROWS,
            file_name="load-test.sql",
            notes="Prueba de carga H6",
        )
        db.add(version)
        db.commit()

        started = time.perf_counter()
        db.execute(
            text(
                """
                INSERT INTO observation
                    (station_id, variable_id, observed_at, value, raw_value, raw_unit,
                     dataset_version_id, quality_flag, is_synthetic)
                SELECT s.id, v.id,
                       timestamptz '2010-01-01 00:00:00+00' + (g * interval '1 hour'),
                       10 + (g % 40) * 0.5, NULL, NULL, :version_id, 'valid', true
                FROM generate_series(1, :rows) AS g
                JOIN LATERAL (SELECT id FROM station ORDER BY id LIMIT 1 OFFSET (g % 15)) s ON true
                JOIN LATERAL (SELECT id FROM variable ORDER BY id LIMIT 1 OFFSET (g % 12)) v ON true
                """
            ),
            {"version_id": version.id, "rows": ROWS},
        )
        db.commit()
        insert_s = time.perf_counter() - started

        total = db.execute(select(func.count(Observation.id))).scalar_one()
        print(f"insertadas={total - before:,} en {insert_s:.1f} s ({ROWS / insert_s:,.0f} reg/s)")
        print(f"{'Consulta':28s} {'p50 ms':>9s} {'p95 ms':>9s}")
        checks = [
            ("KPIs del panorama", lambda: dash.summary(db, dash.Filters())),
            ("Excedencias ECA", lambda: dash.exceedances(db, dash.Filters())),
            ("Serie mensual DBO5", lambda: dash.timeseries(db, dash.Filters(), "DBO5")),
            ("Mapa de estaciones", lambda: dash.station_map(db, dash.Filters(), "DBO5")),
            ("Observaciones (100)", lambda: db.execute(select(Observation.id).limit(100)).all()),
            ("EDA descriptivo", lambda: eda_svc.summary(db, eda_svc.Filters())),
        ]
        for label, fn in checks:
            p50, p95 = measure(fn)
            print(f"{label:28s} {p50:9.1f} {p95:9.1f}")

        # Limpieza garantizada.
        try:
            db.execute(select(func.count(Station.id)).limit(1))
        finally:
            db.execute(text("DELETE FROM observation WHERE dataset_version_id = :v"), {"v": version.id})
            db.execute(text("DELETE FROM dataset_version WHERE id = :v"), {"v": version.id})
            db.execute(text("DELETE FROM dataset WHERE id = :d"), {"d": dataset.id})
            db.commit()
        after = db.execute(select(func.count(Observation.id))).scalar_one()
        print(f"limpieza: {before:,} → {after:,} observaciones (diferencia {after - before})")


if __name__ == "__main__":
    main()
