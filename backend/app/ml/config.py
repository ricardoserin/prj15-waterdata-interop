"""Configuración reproducible del protocolo (parámetros de entrenamiento, validación, optimización y parada).

`default_protocol_config()` ensambla la configuración desde las constantes del código
(specs + training), de modo que el archivo `protocol_config.json` y el endpoint `/ml/config`
nunca se desincronizan de la implementación.
"""

from __future__ import annotations

from app.ml import specs, training


def default_protocol_config() -> dict:
    """Configuración completa del protocolo (incluye las fichas por modelo)."""
    return {
        "seed": training.RANDOM_STATE,
        "target": "DBO5",
        "threshold_mg_l": 15.0,
        "split": {"train": 0.70, "val": 0.15, "test": 0.15},
        "cv": {
            "primary": "TimeSeriesSplit(n_splits=5)",
            "nested": "StratifiedGroupKFold(5 x 3, grupos=estación)",
        },
        "optuna": {
            "sampler": "TPE",
            "pruner": "median",
            "trials": 20,
            "objective": "average_precision",
            "direction": "maximize",
            "train_only": "70%",
        },
        "stopping": {
            "mlp": "early_stopping (n_iter_no_change=15, max_iter=800)",
            "arboles": "n_estimators_fixed",
            "lineales_svm": "convergencia / max_iter",
            "registro": "stop_reason por ejecución",
        },
        "multicriteria": {
            "weights": training.MULTICRITERIA_WEIGHTS,
            "interpretability": training.INTERPRETABILITY,
        },
        "models": {name: specs.ficha(name) for name in specs.MODEL_DEFAULTS},
    }
