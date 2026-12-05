"""M08 · Inferencia individual con severidad y explicación local."""

from __future__ import annotations

import uuid

import numpy as np
import pandas as pd
from sqlalchemy.orm import Session

from app.models import MLExperiment

SEVERITY_BINS = [(0.30, "Baja"), (0.60, "Media"), (0.85, "Alta"), (1.01, "Crítica")]


def severity(probability: float) -> str:
    for threshold, label in SEVERITY_BINS:
        if probability < threshold:
            return label
    return "Crítica"


def _local_explanation(model, vector: list[float], features: list[str]) -> list[dict]:
    try:
        import shap

        imputer = model.named_steps.get("imp") if hasattr(model, "named_steps") else None
        estimator = model.named_steps.get("clf") if hasattr(model, "named_steps") else None
        frame = pd.DataFrame([vector], columns=features)
        transformed = imputer.transform(frame) if imputer is not None else frame
        if estimator is not None and hasattr(estimator, "get_booster"):
            explainer = shap.TreeExplainer(estimator)
            raw = explainer.shap_values(transformed)
            if isinstance(raw, list):
                raw = raw[1] if len(raw) > 1 else raw[0]
            raw = np.asarray(raw)
            if raw.ndim == 3:
                raw = raw[:, :, 1]
            contributions = raw[0]
        elif estimator is not None and hasattr(estimator, "coef_"):
            contributions = np.asarray(estimator.coef_, dtype=float).ravel() * np.asarray(transformed, dtype=float).ravel()
        else:
            return []
        order = np.argsort(-np.abs(contributions))[:5]
        return [
            {
                "feature": features[i],
                "value": round(float(frame.iloc[0, i]), 4) if pd.notna(frame.iloc[0, i]) else None,
                "contribution": round(float(contributions[i]), 5),
            }
            for i in order
        ]
    except Exception:  # noqa: BLE001
        return []


def predict(db: Session, experiment_id: str, features: dict) -> dict:
    try:
        key = uuid.UUID(experiment_id)
    except ValueError:
        raise ValueError("Experimento no válido.") from None
    experiment = db.get(MLExperiment, key)
    if experiment is None or experiment.status != "completed":
        raise ValueError("Experimento no encontrado o incompleto.")

    artifact = (experiment.result or {}).get("artifact") or {}
    if not artifact.get("path"):
        raise ValueError("El experimento no guardó artefacto del modelo; reentrénelo.")

    import joblib

    model = joblib.load(artifact["path"])
    feature_list = list(artifact.get("features") or [])
    medians = artifact.get("medians") or {}
    ranges = artifact.get("feature_ranges") or {}
    vector: list[float] = []
    out_of_range: list[dict] = []
    for name in feature_list:
        raw = features.get(name)
        if raw is None or raw == "":
            raw = medians.get(name)
        if raw is None:
            raise ValueError(f"Falta el valor de la variable «{name}» y no hay mediana de respaldo.")
        value = float(raw)
        vector.append(value)
        bounds = ranges.get(name)
        if bounds and (value < bounds["min"] or value > bounds["max"]):
            out_of_range.append({"feature": name, "value": round(value, 4), "min": bounds["min"], "max": bounds["max"]})

    probability = float(model.predict_proba([vector])[0][1])

    calibration = artifact.get("calibration") or {}
    bins = calibration.get("bins") or []
    nearest = min((b for b in bins if b.get("n")), key=lambda b: abs(b["center"] - probability), default=None)
    calibration_info = None
    if nearest is not None:
        calibration_info = {
            "bin_center": nearest["center"],
            "bin_n": nearest["n"],
            "observed": nearest["observed"],
            "ci_low": nearest["ci_low"],
            "ci_high": nearest["ci_high"],
        }

    return {
        "experiment_id": experiment_id,
        "model": artifact.get("model"),
        "threshold": artifact.get("threshold"),
        "probability": round(probability, 4),
        "predicted_class": "excedencia" if probability >= 0.5 else "sin excedencia",
        "severity": severity(probability),
        "contributions": _local_explanation(model, vector, feature_list),
        "features_used": feature_list,
        "calibration": calibration_info,
        "calibration_global": {"brier": calibration.get("brier"), "ece": calibration.get("ece")},
        "out_of_range": out_of_range,
    }
