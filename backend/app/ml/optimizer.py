"""M08/F7 · Búsqueda de hiperparámetros con Optuna (por modelo, con poda y persistencia)."""

from __future__ import annotations

import os
import threading
import uuid
from datetime import datetime, timezone

import numpy as np
import optuna
from sklearn.metrics import average_precision_score
from sklearn.model_selection import StratifiedGroupKFold, StratifiedKFold
from sqlalchemy.orm import Session

from app.ml import dataset, specs, training
from app.models import OptimizationJob

STORAGE_DIR = os.environ.get("STORAGE_DIR", "/data/storage")


def _build_trial_model(model_name: str, params: dict, ratio: float):
    if model_name == "XGBoost":
        return training._xgb(params, ratio)
    if model_name == "Random Forest":
        return training._rf(params)
    if model_name == "SVM":
        return training._svm(params)
    raise ValueError(f"El modelo «{model_name}» no admite búsqueda Optuna.")


def _suggest(trial, name: str, spec: dict):
    kind = spec.get("kind")
    if kind == "int":
        return trial.suggest_int(name, spec["low"], spec["high"])
    if kind == "float":
        return trial.suggest_float(name, spec["low"], spec["high"], log=spec.get("log", False))
    if kind == "categorical":
        return trial.suggest_categorical(name, spec["choices"])
    raise ValueError(f"Tipo de espacio desconocido para «{name}»: {kind}")


def _serialize(job: OptimizationJob) -> dict:
    return {
        "id": str(job.id),
        "created_at": job.created_at.isoformat() if job.created_at else None,
        "created_by": job.created_by,
        "status": job.status,
        "config": job.config or {},
        "result": job.result or {},
        "error": job.error,
        "progress_total": job.progress_total,
        "progress_current": job.progress_current,
        "started_at": job.started_at.isoformat() if job.started_at else None,
        "finished_at": job.finished_at.isoformat() if job.finished_at else None,
    }


def launch(
    db: Session,
    username: str | None,
    *,
    model: str = "XGBoost",
    trials: int = 20,
    seed: int = 20251107,
    pruner: str = "median",
    study_name: str | None = None,
) -> OptimizationJob:
    space = specs.space(model)
    if not space:
        raise ValueError(
            f"El modelo «{model}» no tiene espacio de búsqueda definido. Disponibles: {', '.join(specs.OPTUNA_MODELS)}."
        )
    job = OptimizationJob(
        created_by=username,
        status="running",
        config={
            "model": model,
            "trials": trials,
            "seed": seed,
            "pruner": pruner,
            "study_name": study_name or f"optuna_{model}_{seed}",
            "metric": "average_precision",
            "cv": "StratifiedGroupKFold(5, grupos=estación)",
            "train_only": "70%",
            "space": space,
        },
        progress_total=trials,
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    threading.Thread(target=_run, args=(str(job.id),), daemon=True).start()
    return job


def _run(job_id: str) -> None:
    from app.db.session import SessionLocal

    with SessionLocal() as db:
        job = db.get(OptimizationJob, uuid.UUID(job_id))
        if job is None:
            return
        try:
            job.started_at = datetime.now(timezone.utc)
            db.commit()
            frame = dataset.build(db)
            train, _, _ = frame.split_train_val_test()
            model = str(job.config.get("model", "XGBoost"))
            trials = int(job.config.get("trials", 20))
            seed = int(job.config.get("seed", 20251107))
            pruner = str(job.config.get("pruner", "median"))
            study_name = str(job.config.get("study_name") or f"optuna_{model}_{seed}")
            result = _study(db, job_id, train, trials, seed, model, pruner, study_name)
            job.result = result
            job.status = "completed"
        except Exception as exc:  # noqa: BLE001
            job.status = "failed"
            job.error = f"{type(exc).__name__}: {exc}"[:2000]
        finally:
            job.finished_at = datetime.now(timezone.utc)
            db.commit()


def _study(db: Session, job_id: str, frame, trials: int, seed: int, model: str, pruner: str, study_name: str) -> dict:
    X, y, groups = frame.X, frame.y, frame.groups
    ratio = float((y == 0).sum() / max((y == 1).sum(), 1))
    g_arr = groups.to_numpy() if hasattr(groups, "to_numpy") else np.asarray(groups)
    space = specs.space(model)
    try:
        splits = list(StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=seed).split(X, y, groups=g_arr))
        cv_method = "StratifiedGroupKFold(5, grupos=estación)"
    except ValueError:
        splits = list(StratifiedKFold(n_splits=5, shuffle=True, random_state=seed).split(X, y))
        cv_method = "StratifiedKFold(5)"

    def objective(trial) -> float:
        params = {name: _suggest(trial, name, spec) for name, spec in space.items()}
        scores = []
        for step, (tr_idx, va_idx) in enumerate(splits):
            if y.iloc[va_idx].nunique() < 2:
                continue
            try:
                fitted = _build_trial_model(model, params, ratio).fit(X.iloc[tr_idx], y.iloc[tr_idx])
                score = average_precision_score(y.iloc[va_idx], fitted.predict_proba(X.iloc[va_idx])[:, 1])
            except Exception:  # noqa: BLE001 — un fold fallido no debe matar el trial
                score = 0.0
            scores.append(score)
            trial.report(float(np.mean(scores)), step=step)
            if trial.should_prune():
                raise optuna.TrialPruned()
        return float(np.mean(scores)) if scores else 0.0

    def callback(study: optuna.Study, trial: optuna.trial.FrozenTrial) -> None:
        job = db.get(OptimizationJob, uuid.UUID(job_id))
        if job is not None and trial.state in (optuna.trial.TrialState.COMPLETE, optuna.trial.TrialState.PRUNED):
            job.progress_current = min(trial.number + 1, trials)
            db.commit()

    os.makedirs(os.path.join(STORAGE_DIR, "optuna"), exist_ok=True)
    backend = optuna.storages.JournalFileBackend(os.path.join(STORAGE_DIR, "optuna", f"{study_name}.log"))
    storage = optuna.storages.JournalStorage(backend)
    try:
        study = optuna.load_study(study_name=study_name, storage=storage)
        resumed = True
    except KeyError:
        study = optuna.create_study(
            study_name=study_name,
            storage=storage,
            direction="maximize",
            sampler=optuna.samplers.TPESampler(seed=seed),
            pruner=_make_pruner(pruner, len(splits)),
        )
        resumed = False

    study.optimize(objective, n_trials=trials, callbacks=[callback], show_progress_bar=False)

    completed = [t for t in study.trials if t.state == optuna.trial.TrialState.COMPLETE]
    pruned = [t for t in study.trials if t.state == optuna.trial.TrialState.PRUNED]
    failed = [t for t in study.trials if t.state == optuna.trial.TrialState.FAIL]
    best_trial = max(completed, key=lambda t: t.value) if completed else None

    trials_out = [
        {
            "trial": t.number,
            "value": round(float(t.value), 5) if t.value is not None else None,
            **{k: (round(v, 5) if isinstance(v, float) else v) for k, v in t.params.items()},
        }
        for t in completed
    ]
    return {
        "trials": trials_out,
        "best": {k: (round(v, 5) if isinstance(v, float) else v) for k, v in best_trial.params.items()} if best_trial else {},
        "best_value": round(float(best_trial.value), 5) if best_trial else None,
        "n_completed": len(completed),
        "n_pruned": len(pruned),
        "n_failed": len(failed),
        "cv_method": cv_method,
        "train_only": "70%",
        "pruner": pruner,
        "study_name": study_name,
        "resumed": resumed,
    }


def _make_pruner(pruner: str, max_resource: int):
    if pruner == "hyperband":
        return optuna.pruners.HyperbandPruner(min_resource=1, max_resource=max(max_resource, 1))
    if pruner == "median":
        return optuna.pruners.MedianPruner(n_startup_trials=5)
    return optuna.pruners.NopPruner()
