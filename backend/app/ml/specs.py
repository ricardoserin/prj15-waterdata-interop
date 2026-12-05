"""Fichas técnicas por modelo (M08): parámetros iniciales editables y espacios de búsqueda Optuna.

Los valores son **iniciales propuestos**; los parámetros finalmente seleccionados por Optuna se
registran por ejecución en `ml_experiment` / `optimization_job` y no se declaran aquí como fijos.
"""

from __future__ import annotations

# Parámetros iniciales editables (lo que el usuario puede sobrescribir por experimento).
MODEL_DEFAULTS: dict[str, dict] = {
    "Regresión logística": {"max_iter": 3000, "class_weight": "balanced"},
    "Random Forest": {
        "n_estimators": 300,
        "max_depth": 8,
        "min_samples_leaf": 4,
        "class_weight": "balanced_subsample",
    },
    "XGBoost": {
        "n_estimators": 220,
        "max_depth": 3,
        "learning_rate": 0.05,
        "subsample": 0.9,
        "colsample_bytree": 0.9,
        "min_child_weight": 2,
    },
    "LightGBM": {
        "n_estimators": 300,
        "max_depth": 8,
        "learning_rate": 0.05,
        "num_leaves": 31,
        "min_child_samples": 4,
        "subsample": 0.9,
        "colsample_bytree": 0.9,
        "class_weight": "balanced",
    },
    "SVM": {"C": 1.0, "gamma": "scale", "class_weight": "balanced"},
    "MLP": {
        "hidden_layer_sizes": [64, 32],
        "max_iter": 800,
        "early_stopping": True,
        "n_iter_no_change": 15,
    },
}

# Espacios de búsqueda Optuna. Cada entrada: {"kind": "int"|"float"|"categorical", ...}
MODEL_SPACES: dict[str, dict] = {
    "Random Forest": {
        "n_estimators": {"kind": "int", "low": 100, "high": 400},
        "max_depth": {"kind": "int", "low": 3, "high": 10},
        "min_samples_leaf": {"kind": "int", "low": 1, "high": 10},
    },
    "XGBoost": {
        "n_estimators": {"kind": "int", "low": 100, "high": 400},
        "max_depth": {"kind": "int", "low": 3, "high": 8},
        "learning_rate": {"kind": "float", "low": 0.01, "high": 0.2, "log": True},
        "subsample": {"kind": "float", "low": 0.6, "high": 1.0},
        "colsample_bytree": {"kind": "float", "low": 0.6, "high": 1.0},
        "min_child_weight": {"kind": "int", "low": 1, "high": 10},
    },
    "LightGBM": {
        "n_estimators": {"kind": "int", "low": 100, "high": 400},
        "max_depth": {"kind": "int", "low": 3, "high": 10},
        "learning_rate": {"kind": "float", "low": 0.01, "high": 0.2, "log": True},
        "num_leaves": {"kind": "int", "low": 8, "high": 64},
        "min_child_samples": {"kind": "int", "low": 1, "high": 20},
        "subsample": {"kind": "float", "low": 0.6, "high": 1.0},
        "colsample_bytree": {"kind": "float", "low": 0.6, "high": 1.0},
    },
    "SVM": {
        "C": {"kind": "float", "low": 0.1, "high": 100.0, "log": True},
    },
}

# Modelos que admiten búsqueda Optuna independiente (tienen espacio definido).
OPTUNA_MODELS: tuple[str, ...] = tuple(MODEL_SPACES.keys())


def defaults(name: str) -> dict:
    """Copia de los parámetros iniciales de un modelo."""
    return dict(MODEL_DEFAULTS.get(name, {}))


def space(name: str) -> dict:
    """Espacio de búsqueda Optuna de un modelo."""
    return dict(MODEL_SPACES.get(name, {}))


def ficha(name: str) -> dict:
    """Ficha técnica de un modelo (parámetros iniciales + espacio de búsqueda)."""
    return {"name": name, "defaults": defaults(name), "space": space(name)}


def fichas() -> list[dict]:
    """Todas las fichas, en orden de definición."""
    return [ficha(name) for name in MODEL_DEFAULTS]
