from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, Field

from app.api.deps import CurrentUser, DbSession, audited, require
from app.ml import dataset as ds
from app.ml import service
from app.services.audit import AuditInfo

router = APIRouter(prefix="/ml", tags=["M08 · Laboratorio de IA"])


class ExperimentIn(BaseModel):
    name: str = Field(min_length=3, max_length=120)
    origin: Literal["all", "synthetic", "real"] = "all"
    cutoff: str = Field(default="2024-01-01", pattern=r"^\d{4}-\d{2}-\d{2}$")
    seed: int = Field(default=20251107, ge=1, le=2_147_483_647)
    threshold: float | None = Field(default=None, ge=0.01, le=100_000)
    source: str | None = Field(default=None, max_length=32)
    model_overrides: dict[str, dict] | None = Field(default=None, description="Sobrescrituras de parámetros iniciales por modelo")


class PredictIn(BaseModel):
    experiment_id: str
    features: dict[str, float | None]


class OptunaIn(BaseModel):
    model: str = Field(default="XGBoost", max_length=32)
    trials: int = Field(default=20, ge=5, le=100)
    seed: int = Field(default=20251107, ge=1, le=2_147_483_647)
    pruner: Literal["median", "hyperband", "none"] = "median"
    study_name: str | None = Field(default=None, max_length=64)


def _detail(exp) -> dict:
    return {
        "id": str(exp.id),
        "created_at": exp.created_at.isoformat() if exp.created_at else None,
        "created_by": exp.created_by_username,
        "name": exp.name,
        "status": exp.status,
        "dataset_hash": exp.dataset_hash,
        "n_rows": exp.n_rows,
        "config": exp.config,
        "result": exp.result,
        "error": exp.error,
        "progress_total": exp.progress_total,
        "progress_current": exp.progress_current,
    }


@router.get("/models", summary="Fichas técnicas por modelo (parámetros iniciales y espacio Optuna)")
def list_models(_: Annotated[CurrentUser, require("ml:read")]) -> list[dict]:
    from app.ml import specs

    return specs.fichas()


@router.get("/config", summary="Configuración reproducible del protocolo")
def protocol_config(_: Annotated[CurrentUser, require("ml:read")]) -> dict:
    from app.ml import config

    return config.default_protocol_config()


@router.get("/dataset", summary="Vista previa del conjunto de modelado (sin entrenar)")
def dataset_preview(
    _: Annotated[CurrentUser, require("ml:read")],
    db: DbSession,
    origin: Literal["all", "synthetic", "real"] = "all",
    threshold: float | None = Query(default=None, ge=0.01, le=100_000),
    source: str | None = Query(default=None, max_length=32),
) -> dict:
    try:
        frame = ds.build(db, origin=origin, threshold=threshold, source=source)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from None
    return frame.meta | {"hash": frame.hash, "split": ds.split_summary(frame)}


@router.post("/experiments", status_code=202, summary="Lanzar el entrenamiento en segundo plano")
def create_experiment(
    audit: Annotated[AuditInfo, audited("M08", "ml.run", "ml_experiment")],
    current: Annotated[CurrentUser, require("ml:train")],
    db: DbSession,
    body: ExperimentIn,
) -> dict:
    try:
        exp = service.launch_experiment(
            db, current.user, name=body.name, origin=body.origin, cutoff=body.cutoff, seed=body.seed, threshold=body.threshold, source=body.source,
            model_overrides=body.model_overrides,
        )
    except service.MLError as exc:
        audit.outcome = "failure"
        audit.note = str(exc)[:400]
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from None
    audit.resource_id = str(exp.id)
    audit.note = f"asíncrono status={exp.status}"
    return _detail(exp)


@router.get("/experiments", summary="Listar experimentos registrados")
def list_experiments(
    _: Annotated[CurrentUser, require("ml:read")],
    db: DbSession,
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> dict:
    items, total = service.list_experiments(db, limit, offset)
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/experiments/{experiment_id}", summary="Detalle de un experimento")
def get_experiment(
    _: Annotated[CurrentUser, require("ml:read")],
    db: DbSession,
    experiment_id: str,
) -> dict:
    import uuid

    try:
        key = uuid.UUID(experiment_id)
    except ValueError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Experimento no encontrado") from None
    exp = service.get_experiment(db, key)
    if exp is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Experimento no encontrado")
    return _detail(exp)


@router.post("/predict", summary="Predicción individual con severidad y explicación")
def predict(
    audit: Annotated[AuditInfo, audited("M08", "ml.predict", "prediction")],
    _: Annotated[CurrentUser, require("ml:read")],
    db: DbSession,
    body: PredictIn,
) -> dict:
    from app.ml import inference

    try:
        result = inference.predict(db, body.experiment_id, body.features)
    except ValueError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND if "no encontrado" in str(exc) else status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from None
    audit.resource_id = body.experiment_id
    audit.note = f"modelo={result['model']} p={result['probability']} severidad={result['severity']}"
    return result


@router.post("/optuna", status_code=201, summary="Lanzar una búsqueda de hiperparámetros en segundo plano")
def start_optimization(
    audit: Annotated[AuditInfo, audited("M08", "ml.optuna", "optimization_job")],
    current: Annotated[CurrentUser, require("ml:train")],
    db: DbSession,
    body: OptunaIn,
) -> dict:
    from app.ml import optimizer

    try:
        job = optimizer.launch(
            db, current.user.username, model=body.model, trials=body.trials, seed=body.seed, pruner=body.pruner, study_name=body.study_name
        )
    except ValueError as exc:
        audit.outcome = "failure"
        audit.note = str(exc)[:400]
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from None
    audit.resource_id = str(job.id)
    audit.note = f"model={body.model} trials={body.trials} pruner={body.pruner}"
    return optimizer._serialize(job)


@router.get("/optuna", summary="Listar búsquedas de hiperparámetros")
def list_optimizations(
    _: Annotated[CurrentUser, require("ml:read")],
    db: DbSession,
    limit: int = Query(default=20, ge=1, le=100),
) -> dict:
    from sqlalchemy import select

    from app.models import OptimizationJob

    rows = db.execute(select(OptimizationJob).order_by(OptimizationJob.created_at.desc()).limit(limit)).scalars().all()
    from app.ml import optimizer

    return {"items": [optimizer._serialize(j) for j in rows], "total": len(rows)}


@router.get("/optuna/{job_id}", summary="Estado de una búsqueda de hiperparámetros")
def get_optimization(
    _: Annotated[CurrentUser, require("ml:read")],
    db: DbSession,
    job_id: str,
) -> dict:
    import uuid

    from app.models import OptimizationJob
    from app.ml import optimizer

    try:
        key = uuid.UUID(job_id)
    except ValueError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Búsqueda no encontrada") from None
    job = db.get(OptimizationJob, key)
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Búsqueda no encontrada")
    return optimizer._serialize(job)
