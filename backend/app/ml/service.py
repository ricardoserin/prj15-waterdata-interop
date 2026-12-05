"""Servicio del laboratorio de IA (M08/M14): construye el dataset, entrena y registra el experimento."""

from __future__ import annotations

import math
import os
import threading
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ml import dataset as ds
from app.ml import training
from app.models import MLExperiment, User


class MLError(ValueError):
    pass


def json_safe(value: Any) -> Any:
    """Convierte NaN/Infinity y tipos de NumPy a JSON válido (PostgreSQL rechaza NaN)."""
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    if isinstance(value, (bool,)):
        return value
    if hasattr(value, "item") and not isinstance(value, (str, bytes)):
        try:
            value = value.item()
        except (ValueError, AttributeError):
            pass
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    return value


def launch_experiment(
    db: Session,
    user: User | None,
    *,
    name: str,
    origin: str = "all",
    cutoff: str = "2024-01-01",
    seed: int = 20251107,
    threshold: float | None = None,
    source: str | None = None,
    model_overrides: dict | None = None,
) -> MLExperiment:
    """Crea el experimento en estado `running` y ejecuta el entrenamiento en segundo plano."""
    try:
        cutoff_dt = datetime.fromisoformat(cutoff)
    except ValueError as exc:
        raise MLError("La fecha de corte no es válida (formato AAAA-MM-DD).") from exc

    experiment = MLExperiment(
        name=name[:160],
        created_by=user.id if user else None,
        created_by_username=user.username if user else None,
        status="running",
        dataset_hash="",
        n_rows=0,
        config={"origin": origin, "cutoff": cutoff, "seed": seed, "threshold": threshold, "source": source, "model_overrides": model_overrides},
        progress_total=PROGRESS_TOTAL,
        progress_current=0,
    )
    db.add(experiment)
    db.commit()
    db.refresh(experiment)
    threading.Thread(target=_run, args=(str(experiment.id), origin, cutoff_dt, seed, threshold, source, model_overrides), daemon=True).start()
    return experiment


# 8 ajustes de modelo + 7 modelos × 5 folds de CV (el stacking no repite CV).
PROGRESS_TOTAL = 8 + 7 * 5


def _run(experiment_id: str, origin: str, cutoff_dt: datetime, seed: int, threshold: float | None, source: str | None, model_overrides: dict | None = None) -> None:
    from app.db.session import SessionLocal

    with SessionLocal() as db:
        experiment = db.get(MLExperiment, uuid.UUID(experiment_id))
        if experiment is None:
            return
        try:
            frame = ds.build(db, origin=origin, threshold=threshold, source=source)
            artifact_dir = os.path.join(os.environ.get("STORAGE_DIR", "/data/storage"), "ml", experiment_id)

            def progress_cb() -> None:
                experiment.progress_current = min(experiment.progress_current + 1, experiment.progress_total)
                db.commit()

            result = training.run(frame, seed, artifact_dir=artifact_dir, progress_cb=progress_cb, model_overrides=model_overrides)
            experiment.status = "completed"
            experiment.dataset_hash = result["dataset"]["hash"]
            experiment.n_rows = result["dataset"]["n_rows"]
            experiment.config = json_safe(
                {
                    "origin": origin,
                    "cutoff": cutoff_dt.date().isoformat(),
                    "seed": seed,
                    "threshold": threshold,
                    "source": source,
                    "target": result["dataset"]["target"],
                    "features": result["dataset"]["features"],
                    "model_overrides": model_overrides,
                }
            )
            experiment.result = json_safe(result)
            experiment.progress_current = experiment.progress_total
        except Exception as exc:  # noqa: BLE001 — se registra el fallo para que quede en la bitácora
            experiment.status = "failed"
            experiment.error = f"{type(exc).__name__}: {exc}"[:2000]
        db.commit()


def list_experiments(db: Session, limit: int = 50, offset: int = 0) -> tuple[list[dict], int]:
    total = db.execute(select(func.count(MLExperiment.id))).scalar_one()
    rows = (
        db.execute(select(MLExperiment).order_by(MLExperiment.created_at.desc()).limit(limit).offset(offset)).scalars().all()
    )
    items = [
        {
            "id": str(r.id),
            "created_at": r.created_at.isoformat() if r.created_at else None,
            "created_by": r.created_by_username,
            "name": r.name,
            "status": r.status,
            "dataset_hash": r.dataset_hash,
            "n_rows": r.n_rows,
            "origin": (r.config or {}).get("origin"),
            "cutoff": (r.config or {}).get("cutoff"),
            "best_model": (r.result or {}).get("best_model"),
            "best_ap": ((r.result or {}).get("best_metrics") or {}).get("average_precision"),
            "best_auc": ((r.result or {}).get("best_metrics") or {}).get("roc_auc"),
            "error": r.error,
        }
        for r in rows
    ]
    return items, total


def get_experiment(db: Session, experiment_id: uuid.UUID) -> MLExperiment | None:
    return db.get(MLExperiment, experiment_id)
