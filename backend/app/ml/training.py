"""Entrenamiento y evaluación de los modelos de H4.

Individuales: regresión logística, Random Forest, XGBoost, LightGBM, SVM y MLP.
Híbridos: soft voting ponderado y stacking con meta-modelo logístico sobre probabilidades out-of-fold.
"""

from __future__ import annotations

import time
from datetime import datetime, timezone

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.base import clone
from sklearn.ensemble import RandomForestClassifier, StackingClassifier, VotingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, confusion_matrix, log_loss, precision_recall_curve, roc_auc_score, roc_curve
from sklearn.inspection import partial_dependence, permutation_importance
from sklearn.model_selection import StratifiedGroupKFold, StratifiedKFold, TimeSeriesSplit
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC
from xgboost import XGBClassifier
from lightgbm import LGBMClassifier

import optuna

from app.ml import specs
from app.ml.dataset import Dataset

RANDOM_STATE = 20251107
XGB_GRID = [
    {"n_estimators": 220, "max_depth": 3, "learning_rate": 0.05},
    {"n_estimators": 320, "max_depth": 4, "learning_rate": 0.05},
    {"n_estimators": 220, "max_depth": 4, "learning_rate": 0.08},
]

# Puntuación multicriterio para la selección del modelo (§13). Pesos justificados:
# el rendimiento predictivo domina; estabilidad, eficiencia e interpretabilidad desempatan.
INTERPRETABILITY = {
    "Regresión logística": 1.0,
    "Random Forest": 0.7,
    "XGBoost": 0.6,
    "LightGBM": 0.6,
    "SVM": 0.5,
    "MLP": 0.3,
    "Híbrido A · soft voting": 0.4,
    "Híbrido B · stacking": 0.3,
}
MULTICRITERIA_WEIGHTS = {"ap": 0.6, "stability": 0.15, "efficiency": 0.10, "interpretability": 0.15}
SENSITIVITY_CONFIGS = [
    ("ponderado (defecto)", {"ap": 0.6, "stability": 0.15, "efficiency": 0.10, "interpretability": 0.15}),
    ("solo rendimiento", {"ap": 1.0, "stability": 0.0, "efficiency": 0.0, "interpretability": 0.0}),
    ("rendimiento + estabilidad", {"ap": 0.7, "stability": 0.3, "efficiency": 0.0, "interpretability": 0.0}),
    ("con énfasis en interpretabilidad", {"ap": 0.4, "stability": 0.1, "efficiency": 0.1, "interpretability": 0.4}),
]


def _lr(params: dict | None = None):
    p = {**specs.defaults("Regresión logística"), **(params or {})}
    return Pipeline(
        [
            ("imp", SimpleImputer(strategy="median")),
            ("sc", StandardScaler()),
            ("clf", LogisticRegression(random_state=RANDOM_STATE, **p)),
        ]
    )


def _rf(params: dict | None = None):
    p = {**specs.defaults("Random Forest"), **(params or {})}
    return Pipeline(
        [
            ("imp", SimpleImputer(strategy="median")),
            ("clf", RandomForestClassifier(n_jobs=2, random_state=RANDOM_STATE, **p)),
        ]
    )


def _xgb(params: dict | None = None, scale_pos_weight: float = 1.0):
    p = {**specs.defaults("XGBoost"), **(params or {})}
    return Pipeline(
        [
            ("imp", SimpleImputer(strategy="median")),
            (
                "clf",
                XGBClassifier(
                    **p,
                    scale_pos_weight=scale_pos_weight,
                    eval_metric="logloss",
                    n_jobs=2,
                    random_state=RANDOM_STATE,
                ),
            ),
        ]
    )


def _lgb(params: dict | None = None):
    p = {**specs.defaults("LightGBM"), **(params or {})}
    return Pipeline(
        [
            ("imp", SimpleImputer(strategy="median")),
            ("clf", LGBMClassifier(n_jobs=2, random_state=RANDOM_STATE, **p)),
        ]
    )


def _svm(params: dict | None = None):
    p = {**specs.defaults("SVM"), **(params or {})}
    return Pipeline(
        [
            ("imp", SimpleImputer(strategy="median")),
            ("sc", StandardScaler()),
            ("clf", SVC(probability=True, random_state=RANDOM_STATE, **p)),
        ]
    )


def _mlp(params: dict | None = None):
    p = {**specs.defaults("MLP"), **(params or {})}
    if isinstance(p.get("hidden_layer_sizes"), list):
        p["hidden_layer_sizes"] = tuple(p["hidden_layer_sizes"])
    return Pipeline(
        [
            ("imp", SimpleImputer(strategy="median")),
            ("sc", StandardScaler()),
            ("clf", MLPClassifier(random_state=RANDOM_STATE, **p)),
        ]
    )


def build_models(xgb_params: dict, ratio: float, overrides: dict | None = None, seed: int = RANDOM_STATE) -> dict:
    """Construye los modelos, aplicando sobrescrituras por modelo (fichas editables)."""
    ov = overrides or {}

    def ovr(name: str) -> dict:
        return ov.get(name) or {}

    def xgb_for(name: str) -> dict:
        return {**xgb_params, **ovr(name)}

    models = {
        "Regresión logística": _lr(ovr("Regresión logística")),
        "Random Forest": _rf(ovr("Random Forest")),
        "XGBoost": _xgb(xgb_for("XGBoost"), ratio),
        "LightGBM": _lgb(ovr("LightGBM")),
        "SVM": _svm(ovr("SVM")),
        "MLP": _mlp(ovr("MLP")),
    }
    models["Híbrido A · soft voting"] = VotingClassifier(
        estimators=[
            ("lr", _lr(ovr("Regresión logística"))),
            ("rf", _rf(ovr("Random Forest"))),
            ("xgb", _xgb(xgb_for("XGBoost"), ratio)),
            ("lgb", _lgb(ovr("LightGBM"))),
            ("svm", _svm(ovr("SVM"))),
            ("mlp", _mlp(ovr("MLP"))),
        ],
        voting="soft",
        n_jobs=1,
    )
    models["Híbrido B · stacking"] = StackingClassifier(
        estimators=[
            ("lr", _lr(ovr("Regresión logística"))),
            ("rf", _rf(ovr("Random Forest"))),
            ("xgb", _xgb(xgb_for("XGBoost"), ratio)),
            ("lgb", _lgb(ovr("LightGBM"))),
            ("svm", _svm(ovr("SVM"))),
        ],
        final_estimator=LogisticRegression(max_iter=2000, class_weight="balanced", random_state=seed),
        cv=3,
        stack_method="predict_proba",
        n_jobs=1,
    )
    return models


def _mlp_loss_curve(model) -> list[float] | None:
    """Curva de pérdida del MLP (si está disponible)."""
    est = model.named_steps.get("clf") if hasattr(model, "named_steps") else None
    if est is not None and hasattr(est, "loss_curve_"):
        return [round(float(v), 5) for v in est.loss_curve_]
    return None


def _learning_curve(model, X, y, seed, sizes=(0.3, 0.5, 0.7, 0.9)) -> dict | None:
    """Curva de aprendizaje (AP de entrenamiento/validación frente al tamaño de muestra)."""
    from sklearn.model_selection import learning_curve

    try:
        train_sizes, train_scores, val_scores = learning_curve(
            model, X, y, train_sizes=sizes, cv=StratifiedKFold(3, shuffle=True, random_state=seed),
            scoring="average_precision", n_jobs=1, random_state=seed
        )
        if not (np.isfinite(train_scores).all() and np.isfinite(val_scores).all()):
            return None
        return {
            "train_sizes": [int(t) for t in train_sizes],
            "train_ap_mean": [round(float(s), 4) for s in train_scores.mean(axis=1)],
            "val_ap_mean": [round(float(s), 4) for s in val_scores.mean(axis=1)],
        }
    except Exception:  # noqa: BLE001 — la curva no debe romper el experimento
        return None


def _ece(y: np.ndarray, proba: np.ndarray, bins: int = 10) -> float:
    edges = np.linspace(0, 1, bins + 1)
    total = 0.0
    for lo, hi in zip(edges[:-1], edges[1:]):
        mask = (proba >= lo) & (proba < hi if hi < 1 else proba <= hi)
        if mask.sum() == 0:
            continue
        total += abs(y[mask].mean() - proba[mask].mean()) * mask.mean()
    return float(total)


def _downsample(x: np.ndarray, y: np.ndarray, max_points: int = 60) -> list[list[float]]:
    if len(x) <= max_points:
        idx = np.arange(len(x))
    else:
        idx = np.unique(np.linspace(0, len(x) - 1, max_points).astype(int))
    return [[round(float(x[i]), 4), round(float(y[i]), 4)] for i in idx]


def evaluate(y_true, proba, threshold: float = 0.5) -> dict:
    y = np.asarray(y_true).astype(int)
    p = np.asarray(proba, dtype=float)
    pred = (p >= threshold).astype(int)
    tn, fp, fn, tp = confusion_matrix(y, pred, labels=[0, 1]).ravel()
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    specificity = tn / (tn + fp) if (tn + fp) else 0.0
    accuracy = (tp + tn) / len(y)
    balanced = (recall + specificity) / 2
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    beta2 = 4
    f2 = (1 + beta2) * precision * recall / (beta2 * precision + recall) if (precision + recall) else 0.0

    fpr, tpr, _ = roc_curve(y, p)
    prec, rec, _ = precision_recall_curve(y, p)
    edges = np.linspace(0, 1, 11)
    calibration = []
    for lo, hi in zip(edges[:-1], edges[1:]):
        mask = (p >= lo) & (p < hi if hi < 1 else p <= hi)
        calibration.append(
            {
                "bin": f"{lo:.1f}–{hi:.1f}",
                "mean_predicted": round(float(p[mask].mean()), 4) if mask.any() else None,
                "fraction_positive": round(float(y[mask].mean()), 4) if mask.any() else None,
                "n": int(mask.sum()),
            }
        )

    return {
        "n": int(len(y)),
        "threshold": threshold,
        "confusion": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
        "accuracy": round(float(accuracy), 4),
        "balanced_accuracy": round(float(balanced), 4),
        "precision": round(float(precision), 4),
        "recall": round(float(recall), 4),
        "specificity": round(float(specificity), 4),
        "f1": round(float(f1), 4),
        "f2": round(float(f2), 4),
        "roc_auc": round(float(roc_auc_score(y, p)), 4),
        "average_precision": round(float(average_precision_score(y, p)), 4),
        "brier": round(float(brier_score_loss(y, p)), 4),
        "log_loss": round(float(log_loss(y, p)), 4),
        "ece": round(_ece(y, p), 4),
        "roc_curve": _downsample(fpr, tpr),
        "pr_curve": _downsample(rec[::-1], prec[::-1]),
        "calibration": calibration,
        "proba": p,
    }


def _bootstrap(y, p, fn, n: int = 800) -> dict:
    rng = np.random.default_rng(RANDOM_STATE)
    values = []
    for _ in range(n):
        idx = rng.integers(0, len(y), len(y))
        if len(np.unique(y[idx])) < 2:
            continue
        values.append(fn(y[idx], p[idx]))
    values = np.array(values)
    return {
        "mean": round(float(values.mean()), 4),
        "low": round(float(np.percentile(values, 2.5)), 4),
        "high": round(float(np.percentile(values, 97.5)), 4),
        "n": int(len(values)),
    }


def _cv_scores(model, X: pd.DataFrame, y: pd.Series, dates: pd.Series, progress_cb=None) -> dict:
    """Validación cruzada temporal: bloques contiguos de tiempo, sin mezclar futuro con pasado."""
    order = dates.argsort().to_numpy()
    Xs, ys = X.iloc[order], y.iloc[order]
    splitter = TimeSeriesSplit(n_splits=5)
    rows = []
    for train_idx, val_idx in splitter.split(Xs):
        if ys.iloc[val_idx].nunique() < 2:
            continue
        fitted = clone(model).fit(Xs.iloc[train_idx], ys.iloc[train_idx])
        proba = fitted.predict_proba(Xs.iloc[val_idx])[:, 1]
        metrics = evaluate(ys.iloc[val_idx], proba)
        rows.append(
            {
                "average_precision": metrics["average_precision"],
                "roc_auc": metrics["roc_auc"],
                "balanced_accuracy": metrics["balanced_accuracy"],
                "n": metrics["n"],
                "positives": int(ys.iloc[val_idx].sum()),
            }
        )
        if progress_cb:
            progress_cb()
    if not rows:
        return {"folds": [], "mean": {}, "std": {}}
    frame = pd.DataFrame(rows)
    return {
        "folds": rows,
        "mean": {k: round(float(frame[k].mean()), 4) for k in frame.columns},
        "std": {k: round(float(frame[k].std(ddof=1)), 4) for k in frame.columns},
    }


def _nested_optuna_xgb(
    X: pd.DataFrame, y: pd.Series, groups, ratio: float, seed: int, n_trials: int = 8
) -> dict:
    """CV anidada 5×3 para XGBoost con agrupación por estación.

    Los folds externos e internos usan StratifiedGroupKFold con la estación como grupo para que
    ninguna estación aparezca a la vez en entrenamiento y validación; si la estratificación por
    grupo no es viable (algún grupo con una sola clase) se degrada a StratifiedKFold y se anota.
    """
    g_arr = groups.to_numpy() if hasattr(groups, "to_numpy") else np.asarray(groups)
    trials: list[dict] = []
    outer_metrics: list[dict] = []

    def _splits(X_, y_, g_, n_splits):
        try:
            return (
                list(StratifiedGroupKFold(n_splits=n_splits, shuffle=True, random_state=seed).split(X_, y_, groups=g_)),
                "StratifiedGroupKFold",
            )
        except ValueError:
            return (
                list(StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=seed).split(X_, y_)),
                "StratifiedKFold",
            )

    outer_splits, outer_cv = _splits(X, y, g_arr, 5)
    if not outer_splits:
        return {"best_params": dict(XGB_GRID[0]), "trials": [], "outer_metrics": [], "cv": "none"}

    def objective(trial, Xt: pd.DataFrame, yt: pd.Series, gt) -> float:
        params = {
            "n_estimators": trial.suggest_int("n_estimators", 100, 400),
            "max_depth": trial.suggest_int("max_depth", 3, 8),
            "learning_rate": trial.suggest_float("learning_rate", 0.01, 0.2, log=True),
            "subsample": trial.suggest_float("subsample", 0.6, 1.0),
            "colsample_bytree": trial.suggest_float("colsample_bytree", 0.6, 1.0),
            "min_child_weight": trial.suggest_int("min_child_weight", 1, 10),
        }
        inner_splits, _ = _splits(Xt, yt, gt, 3)
        scores = []
        for tr_idx, va_idx in inner_splits:
            if yt.iloc[va_idx].nunique() < 2:
                continue
            model = _xgb(params, ratio).fit(Xt.iloc[tr_idx], yt.iloc[tr_idx])
            scores.append(average_precision_score(yt.iloc[va_idx], model.predict_proba(Xt.iloc[va_idx])[:, 1]))
        return float(np.mean(scores)) if scores else 0.0

    for fold, (tr_idx, va_idx) in enumerate(outer_splits, start=1):
        Xt, yt = X.iloc[tr_idx], y.iloc[tr_idx]
        gt = g_arr[tr_idx]
        study = optuna.create_study(direction="maximize", sampler=optuna.samplers.TPESampler(seed=seed + fold))
        study.optimize(lambda t: objective(t, Xt, yt, gt), n_trials=n_trials, show_progress_bar=False)
        for t in study.trials:
            if t.state != optuna.trial.TrialState.COMPLETE:
                continue
            trials.append({"fold": fold, "trial": t.number, "value": round(t.value, 5), **{k: v for k, v in t.params.items()}})
        model = _xgb(dict(study.best_params), ratio).fit(Xt, yt)
        proba = model.predict_proba(X.iloc[va_idx])[:, 1]
        metrics = evaluate(y.iloc[va_idx], proba)
        outer_metrics.append(
            {
                "fold": fold,
                "best_params": {k: round(v, 5) if isinstance(v, float) else v for k, v in study.best_params.items()},
                "average_precision": metrics["average_precision"],
                "roc_auc": metrics["roc_auc"],
                "balanced_accuracy": metrics["balanced_accuracy"],
                "n": metrics["n"],
            }
        )

    final = optuna.create_study(direction="maximize", sampler=optuna.samplers.TPESampler(seed=seed))
    final.optimize(lambda t: objective(t, X, y, g_arr), n_trials=n_trials, show_progress_bar=False)
    return {"best_params": dict(final.best_params), "trials": trials, "outer_metrics": outer_metrics, "cv": outer_cv}


def _delong(y, score_a, score_b) -> dict | None:
    """Prueba de DeLong para la diferencia de ROC-AUC de dos modelos sobre el mismo conjunto.

    Implementa la varianza/covarianza por los componentes estructurales S10 y S01 (DeLong et al., 1988).
    """
    y_arr = np.asarray(y, dtype=float)
    sa = np.asarray(score_a, dtype=float)
    sb = np.asarray(score_b, dtype=float)

    def structure(score):
        pos = score[y_arr == 1]
        neg = score[y_arr == 0]
        m, n = len(pos), len(neg)
        if m < 2 or n < 2:
            return None
        v10 = np.array([((neg < p).sum() + 0.5 * (neg == p).sum()) / n for p in pos])
        v01 = np.array([((pos > q).sum() + 0.5 * (pos == q).sum()) / m for q in neg])
        auc = float(v10.mean())
        var = v10.var(ddof=1) / m + v01.var(ddof=1) / n
        return {"auc": auc, "var": var, "v10": v10, "v01": v01, "m": m, "n": n}

    a = structure(sa)
    b = structure(sb)
    if a is None or b is None:
        return None
    cov10 = np.cov(a["v10"], b["v10"], ddof=1)[0, 1] if a["m"] > 1 else 0.0
    cov01 = np.cov(a["v01"], b["v01"], ddof=1)[0, 1] if a["n"] > 1 else 0.0
    covariance = cov10 / a["m"] + cov01 / a["n"]
    difference = a["auc"] - b["auc"]
    var = max(a["var"] + b["var"] - 2 * covariance, 1e-12)
    z = difference / np.sqrt(var)
    p = 2 * (1 - stats.norm.cdf(abs(z)))
    return {
        "auc_a": round(a["auc"], 4),
        "auc_b": round(b["auc"], 4),
        "difference": round(difference, 4),
        "ci_low": round(difference - 1.96 * np.sqrt(var), 4),
        "ci_high": round(difference + 1.96 * np.sqrt(var), 4),
        "z": round(float(z), 4),
        "p_value": round(float(p), 4),
        "n": int(len(y_arr)),
    }


def _calibration(y, proba, seed: int, n_bins: int = 10, n_boot: int = 200) -> dict:
    """Calibración empírica por bins con IC de la fracción positiva (bootstrap)."""
    y_arr = np.asarray(y, dtype=float)
    proba = np.asarray(proba, dtype=float)
    rng = np.random.default_rng(seed)
    edges = np.linspace(0.0, 1.0, n_bins + 1)
    bins = []
    for i in range(n_bins):
        lo, hi = edges[i], edges[i + 1]
        mask = (proba >= lo) & (proba < hi) if i < n_bins - 1 else (proba >= lo) & (proba <= hi)
        n = int(mask.sum())
        if n == 0:
            bins.append({"center": round((lo + hi) / 2, 4), "n": 0, "observed": None, "ci_low": None, "ci_high": None})
            continue
        observed = float(y_arr[mask].mean())
        resampled = np.array([y_arr[mask][rng.integers(0, n, n)].mean() for _ in range(n_boot)])
        bins.append(
            {
                "center": round(float(proba[mask].mean()), 4),
                "n": n,
                "observed": round(observed, 4),
                "ci_low": round(float(np.percentile(resampled, 2.5)), 4),
                "ci_high": round(float(np.percentile(resampled, 97.5)), 4),
            }
        )
    brier = float(np.mean((proba - y_arr) ** 2))
    ece = float(sum(b["n"] / len(y_arr) * abs((b["observed"] or b["center"]) - b["center"]) for b in bins if b["n"] > 0))
    return {
        "bins": bins,
        "brier": round(brier, 4),
        "ece": round(ece, 4),
        "n_bins": n_bins,
        "n_boot": n_boot,
        "method": "calibración empírica por bins + bootstrap de la fracción positiva",
    }


def _mc_nemar(y, p_a, p_b) -> dict:
    a = (np.asarray(p_a) >= 0.5).astype(int) == np.asarray(y)
    b = (np.asarray(p_b) >= 0.5).astype(int) == np.asarray(y)
    only_a = int((a & ~b).sum())
    only_b = int((b & ~a).sum())
    n = only_a + only_b
    p = float(stats.binomtest(only_a, n, 0.5).pvalue) if n else None
    return {"a_only_correct": only_a, "b_only_correct": only_b, "p_value": round(p, 4) if p is not None else None, "n_discordant": n}


def _holm(pairs: list[dict]) -> list[dict]:
    ordered = sorted(pairs, key=lambda x: x["p_value"])
    m = len(ordered)
    out, previous = [], 0.0
    for i, item in enumerate(ordered, start=1):
        adjusted = min(1.0, max(previous, item["p_value"] * (m - i + 1)))
        previous = adjusted
        out.append({**item, "p_holm": round(adjusted, 4)})
    return out


def _stop_reason(model) -> str:
    """Razón de finalización del entrenamiento de un modelo (condiciones de parada).

    - Árboles (RF/XGBoost): número fijo de estimadores.
    - MLP: early_stopping si no agotó max_iter.
    - Iterativos (LR/SVC): convergencia o agotamiento de max_iter.
    """
    est = model.named_steps.get("clf") if hasattr(model, "named_steps") else model
    if est is None:
        return "ensemble_fit"
    if hasattr(est, "n_estimators"):
        return "n_estimators_fixed"
    if hasattr(est, "n_iter_"):
        max_iter = getattr(est, "max_iter", -1)
        if hasattr(est, "early_stopping") and getattr(est, "early_stopping", False):
            return "early_stopping" if est.n_iter_ < max_iter else "max_iter"
        if max_iter is not None and max_iter >= 0:
            return "converged" if est.n_iter_ < max_iter else "max_iter_reached"
        return "converged"
    return "ensemble_fit"


def _runtime_info() -> dict:
    """Versiones de librerías, hardware y commit para reproducibilidad (§18)."""
    import importlib.metadata as md
    import os
    import platform
    import subprocess
    import sys

    libs = ["scikit-learn", "xgboost", "lightgbm", "optuna", "shap", "numpy", "pandas", "scipy"]
    versions = {}
    for lib in libs:
        try:
            versions[lib] = md.version(lib)
        except Exception:  # noqa: BLE001
            versions[lib] = None
    commit = None
    try:
        commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, timeout=2).stdout.strip() or None
    except Exception:  # noqa: BLE001
        commit = None
    return {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "cpu_count": os.cpu_count(),
        "libraries": versions,
        "git_commit": commit,
    }


def run(dataset: Dataset, seed: int = RANDOM_STATE, artifact_dir: str | None = None, progress_cb=None, model_overrides: dict | None = None) -> dict:
    started = time.perf_counter()
    environment = _runtime_info()
    train, val, test = dataset.split_train_val_test()
    if len(train) < 120 or len(val) < 30 or len(test) < 60:
        raise ValueError("La partición 70/15/15 deja muy pocos registros para entrenar, validar o evaluar.")
    for part_name, part in (("entrenamiento", train), ("validación", val), ("prueba", test)):
        if part.y.nunique() < 2:
            raise ValueError(f"El conjunto de {part_name} no contiene ambas clases.")

    ratio = float((train.y == 0).sum() / max((train.y == 1).sum(), 1))
    optuna_result = _nested_optuna_xgb(train.X, train.y, train.groups, ratio, seed, n_trials=8)
    best_params = optuna_result["best_params"]
    trials = optuna_result["trials"]

    models = build_models(best_params, ratio, overrides=model_overrides, seed=seed)

    results = {}
    fitted = {}
    for name, model in models.items():
        t0 = time.perf_counter()
        model.fit(train.X, train.y)
        train_seconds = round(time.perf_counter() - t0, 3)
        fitted[name] = model
        if progress_cb:
            progress_cb()
        t0 = time.perf_counter()
        proba_val = model.predict_proba(val.X)[:, 1]
        proba_test = model.predict_proba(test.X)[:, 1]
        infer_seconds = round(time.perf_counter() - t0, 3)
        val_metrics = evaluate(val.y, proba_val)
        val_metrics.pop("proba", None)
        metrics = evaluate(test.y, proba_test)
        metrics["ap_ci"] = _bootstrap(np.asarray(test.y), proba_test, average_precision_score)
        metrics["auc_ci"] = _bootstrap(np.asarray(test.y), proba_test, roc_auc_score)
        metrics.pop("proba", None)
        results[name] = {
            "metrics": metrics,
            "val_metrics": val_metrics,
            "stop_reason": _stop_reason(model),
            "timing": {"train_seconds": train_seconds, "infer_seconds": infer_seconds},
            "cv": _cv_scores(model, train.X, train.y, train.dates, progress_cb=progress_cb)
            if not name.startswith("Híbrido B")
            else {"folds": [], "mean": {}, "std": {}, "note": "El stacking reentrena tres modelos por fold; su costo se reserva para la evaluación de prueba."},
            "params": best_params if name == "XGBoost" else {},
        }

    # CV anidada (5 externos × 3 internos con Optuna) para XGBoost, expuesta aparte.
    outer = optuna_result["outer_metrics"]
    if outer:
        frame_outer = pd.DataFrame(outer)
        results["XGBoost"]["cv_nested"] = {
            "method": "Optuna · 5 folds externos estratificados × 3 inner folds",
            "folds": outer,
            "mean": {k: round(float(frame_outer[k].mean()), 4) for k in ("average_precision", "roc_auc", "balanced_accuracy")},
            "std": {k: round(float(frame_outer[k].std(ddof=1)), 4) for k in ("average_precision", "roc_auc", "balanced_accuracy")},
        }

    # Selección multicriterio sobre validación (15 %), nunca sobre prueba (§13): rendimiento (AP),
    # estabilidad (1 − desviación CV), eficiencia (tiempo de entrenamiento) e interpretabilidad.
    scores = _multicriteria_scores(results, MULTICRITERIA_WEIGHTS)
    ranking = sorted(results.items(), key=lambda kv: scores[kv[0]], reverse=True)
    best_name = ranking[0][0]
    best = results[best_name]
    selection = {
        "method": "puntuación ponderada multicriterio",
        "weights": MULTICRITERIA_WEIGHTS,
        "scores": scores,
        "sensitivity": [
            {
                "config": label,
                "weights": w,
                "top": [n for n, _ in sorted(results.items(), key=lambda kv: _multicriteria_scores(results, w)[kv[0]], reverse=True)[:3]],
            }
            for label, w in SENSITIVITY_CONFIGS
        ],
    }

    # H2 compara el mejor modelo frente a la línea base. Si la línea base gana, se compara el mejor
    # híbrido (la hipótesis habla de híbridos) y se declara explícitamente.
    hybrids = [n for n in results if n.startswith("Híbrido")]
    best_hybrid = max(hybrids, key=lambda n: results[n]["val_metrics"]["average_precision"]) if hybrids else None
    compare_name = best_name if best_name != "Regresión logística" else (best_hybrid or "Regresión logística")
    compare_proba = fitted[compare_name].predict_proba(test.X)[:, 1]
    lr_proba = fitted["Regresión logística"].predict_proba(test.X)[:, 1]

    mc = _mc_nemar(np.asarray(test.y), compare_proba, lr_proba)
    rng = np.random.default_rng(seed)
    diffs = []
    for _ in range(600):
        idx = rng.integers(0, len(test.y), len(test.y))
        if len(np.unique(np.asarray(test.y)[idx])) < 2:
            continue
        diffs.append(
            average_precision_score(np.asarray(test.y)[idx], compare_proba[idx])
            - average_precision_score(np.asarray(test.y)[idx], lr_proba[idx])
        )
    diffs_arr = np.array(diffs)
    bootstrap = {
        "mean_difference": round(float(diffs_arr.mean()), 4) if len(diffs_arr) else None,
        "low": round(float(np.percentile(diffs_arr, 2.5)), 4) if len(diffs_arr) else None,
        "high": round(float(np.percentile(diffs_arr, 97.5)), 4) if len(diffs_arr) else None,
        "p_two_sided": round(min(1.0, float(2 * min((diffs_arr <= 0).mean(), (diffs_arr >= 0).mean()))), 4) if len(diffs_arr) else None,
        "n": int(len(diffs_arr)),
        "comparison": f"{compare_name} vs Regresión logística",
    }

    runner_up = ranking[1][0] if len(ranking) > 1 else None
    delong = None
    if runner_up:
        delong = _delong(
            np.asarray(test.y),
            fitted[best_name].predict_proba(test.X)[:, 1],
            fitted[runner_up].predict_proba(test.X)[:, 1],
        )
        if delong:
            delong["comparison"] = f"{best_name} vs {runner_up}"

    fold_ap = {name: [f["average_precision"] for f in res["cv"]["folds"]] for name, res in results.items() if res["cv"]["folds"]}
    common = min(len(v) for v in fold_ap.values()) if fold_ap else 0
    friedman = None
    wilcoxon = []
    if common >= 3:
        groups = [fold_ap[name][:common] for name in fold_ap]
        stat, p = stats.friedmanchisquare(*groups)
        friedman = {"statistic": round(float(stat), 4), "p_value": round(float(p), 4), "blocks": common, "models": len(fold_ap)}
        for i, a in enumerate(fold_ap):
            for b in list(fold_ap)[i + 1 :]:
                try:
                    wp = float(stats.wilcoxon(fold_ap[a][:common], fold_ap[b][:common]).pvalue)
                except ValueError:
                    continue
                wilcoxon.append({"a": a, "b": b, "p_value": round(wp, 4)})
        wilcoxon = _holm(wilcoxon)

    shap_payload = _shap_payload(fitted, "XGBoost", train, test, top=12)
    shap_payload["explained_model"] = "XGBoost"
    shap_payload["selected_model"] = best_name

    explanations = _explanations(fitted, best_name, test)

    best_test_proba = fitted[best_name].predict_proba(test.X)[:, 1]
    calibration = _calibration(np.asarray(test.y), best_test_proba, seed)
    feature_ranges = {
        str(f): {"min": round(float(train.X[f].min()), 4), "max": round(float(train.X[f].max()), 4)}
        for f in train.X.columns
    }

    learning = {
        "mlp_loss_curve": _mlp_loss_curve(fitted.get("MLP")),
        "best_model_learning_curve": (
            _learning_curve(fitted[best_name], train.X, train.y, seed) if not best_name.startswith("Híbrido") else None
        ),
    }

    error_analysis = _error_analysis(fitted[best_name], test)
    lime_idx = int(np.argmax(fitted[best_name].predict_proba(test.X)[:, 1]))
    lime_payload = {
        "case": "predicción más confiada de la prueba",
        "method": "LIME (surrogado local lineal con Ridge)",
        "contributions": _lime_surrogate(fitted[best_name], test.X.iloc[lime_idx].to_numpy(), train, seed),
    }

    artifact = None
    if artifact_dir:
        import hashlib
        import joblib
        import os

        os.makedirs(artifact_dir, exist_ok=True)
        version = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f")
        path = os.path.join(artifact_dir, f"model_v{version}.joblib")
        joblib.dump(fitted[best_name], path)
        checksum = hashlib.sha256(open(path, "rb").read()).hexdigest()
        medians = {str(f): round(float(v), 4) for f, v in train.X.median().items()}
        artifact = {
            "path": path,
            "version": version,
            "checksum_sha256": checksum,
            "model": best_name,
            "features": dataset.meta["features"],
            "threshold": dataset.meta["threshold"],
            "medians": medians,
            "calibration": calibration,
            "feature_ranges": feature_ranges,
        }

    elapsed = round(time.perf_counter() - started, 1)
    top_features = [f["feature"] for f in shap_payload.get("global", [])[:4]]
    return {
        "dataset": dataset.meta
        | {
            "hash": dataset.hash,
            "split": "cronológica 70/15/15",
            "train_rows": int(len(train)),
            "val_rows": int(len(val)),
            "test_rows": int(len(test)),
            "train_positives": int(train.y.sum()),
            "val_positives": int(val.y.sum()),
            "test_positives": int(test.y.sum()),
        },
        "models": results,
        "ranking": [name for name, _ in ranking],
        "best_model": best_name,
        "best_metrics": best["metrics"],
        "comparison": {"name": compare_name, "vs": "Regresión logística"},
        "tuning": {
            "method": "Optuna · CV anidada 5×3 (XGBoost)",
            "cv": optuna_result.get("cv"),
            "trials": trials,
            "best": best_params,
            "outer_metrics": optuna_result["outer_metrics"],
        },
        "stats": {"mcnemar": mc, "bootstrap_ap_difference": bootstrap, "friedman": friedman, "wilcoxon": wilcoxon, "delong": delong},
        "calibration": calibration,
        "shap": shap_payload,
        "explanations": explanations,
        "artifact": artifact,
        "elapsed_seconds": elapsed,
        "learning": learning,
        "selection": selection,
        "error_analysis": error_analysis,
        "lime": lime_payload,
        "interpretation": _interpretation(
            dataset.meta, best_name, best["metrics"], mc, bootstrap, top_features, len(test), int(test.y.sum()), compare_name
        ),
        "seed": seed,
        "environment": environment,
    }


def _shap_payload(fitted, best_name: str, train: Dataset, test: Dataset, top: int = 12) -> dict:
    try:
        import shap

        model = fitted[best_name]
        imputer = model.named_steps.get("imp") if hasattr(model, "named_steps") else None
        estimator = model.named_steps.get("clf") if hasattr(model, "named_steps") else None
        if imputer is None or estimator is None or not hasattr(estimator, "get_booster"):
            return _linear_fallback(fitted, best_name, train, top)
        sample = test.X if len(test.X) <= 400 else test.X.sample(400, random_state=RANDOM_STATE)
        transformed = imputer.transform(sample)
        explainer = shap.TreeExplainer(estimator)
        values = explainer.shap_values(transformed)
        if isinstance(values, list):
            values = values[1] if len(values) > 1 else values[0]
        values = np.asarray(values)
        if values.ndim == 3:
            values = values[:, :, 1]
        names = list(sample.columns)
        mean_abs = np.abs(values).mean(axis=0)
        mean = values.mean(axis=0)
        order = np.argsort(mean_abs)[::-1][:top]
        global_importance = [
            {"feature": names[i], "mean_abs_shap": round(float(mean_abs[i]), 5), "mean_shap": round(float(mean[i]), 5)}
            for i in order
        ]
        proba = model.predict_proba(sample)[:, 1]
        y_true = test.y.loc[sample.index].to_numpy()
        local = _local_cases(values, names, sample, proba, y_true, test)
        return {"method": "SHAP TreeExplainer", "global": global_importance, "local": local}
    except Exception as exc:  # noqa: BLE001 — la explicabilidad no debe romper el experimento
        fallback = _linear_fallback(fitted, best_name, train, top)
        fallback["note"] = f"SHAP no disponible ({type(exc).__name__}); se usó importancia por permutación."
        return fallback


def _linear_fallback(fitted, best_name: str, train: Dataset, top: int) -> dict:
    model = fitted[best_name]
    estimator = model.named_steps.get("clf") if hasattr(model, "named_steps") else None
    names = list(train.X.columns)
    if estimator is not None and hasattr(estimator, "feature_importances_"):
        weights = np.asarray(estimator.feature_importances_, dtype=float)
        method = "Importancia por impureza (sin SHAP)"
    elif estimator is not None and hasattr(estimator, "coef_"):
        weights = np.abs(np.asarray(estimator.coef_, dtype=float)).ravel()
        method = "Coeficientes estandarizados (sin SHAP)"
    else:
        return {"method": "No disponible", "global": []}
    order = np.argsort(weights)[::-1][:top]
    return {"method": method, "global": [{"feature": names[i], "mean_abs_shap": round(float(weights[i]), 5), "mean_shap": 0.0} for i in order]}


def _local_cases(values: np.ndarray, names: list[str], sample: pd.DataFrame, proba: np.ndarray, y_true: np.ndarray, test: Dataset) -> list[dict]:
    """Tres casos concretos: verdadero positivo, falso positivo y falso negativo más seguros."""
    pred = (proba >= 0.5).astype(int)
    candidates = [
        ("Verdadero positivo", (pred == 1) & (y_true == 1)),
        ("Falso positivo", (pred == 1) & (y_true == 0)),
        ("Falso negativo", (pred == 0) & (y_true == 1)),
    ]
    out = []
    for label, mask in candidates:
        idx = np.flatnonzero(mask)
        if len(idx) == 0:
            continue
        confidence = proba[idx] if label != "Falso negativo" else 1 - proba[idx]
        pick = int(idx[np.argmax(confidence)])
        contrib = values[pick]
        order = np.argsort(np.abs(contrib))[::-1][:5]
        out.append(
            {
                "case": label,
                "probability": round(float(proba[pick]), 3),
                "station": str(test.groups.iloc[pick]),
                "month": str(test.dates.iloc[pick])[:10],
                "contributions": [
                    {
                        "feature": names[i],
                        "value": round(float(sample.iloc[pick, i]), 4) if pd.notna(sample.iloc[pick, i]) else None,
                        "shap": round(float(contrib[i]), 5),
                    }
                    for i in order
                ],
            }
        )
    return out


def _explanations(fitted, best_name: str, test: Dataset, top: int = 12) -> dict:
    """Importancia por permutación y dependence plots (PDP) del modelo seleccionado."""
    model = fitted[best_name]
    permutation: list[dict] = []
    try:
        result = permutation_importance(
            model,
            test.X,
            test.y,
            scoring="average_precision",
            n_repeats=10,
            random_state=RANDOM_STATE,
            n_jobs=2,
        )
        permutation = sorted(
            (
                {"feature": str(name), "mean": round(float(mean), 5), "std": round(float(std), 5)}
                for name, mean, std in zip(test.X.columns, result.importances_mean, result.importances_std)
            ),
            key=lambda item: -abs(item["mean"]),
        )[:top]
    except Exception:  # noqa: BLE001 — la explicabilidad no debe romper el experimento
        permutation = []

    pdp: list[dict] = []
    features = [p["feature"] for p in permutation[:3]] or list(test.X.columns[:3])
    for feature in features:
        try:
            result = partial_dependence(model, test.X, features=[feature], kind="average", grid_resolution=30)
            grid_values = getattr(result, "grid_values")
            values = getattr(result, "average")

            grid_array = np.asarray(grid_values[0]).ravel() if isinstance(grid_values, (list, tuple)) else np.asarray(grid_values).ravel()
            data = np.asarray(values)
            if data.ndim == 2 and data.shape[0] == 2 and data.shape[1] > 2:
                data = data[1]
            elif data.ndim == 2 and data.shape[1] == 2:
                data = data[:, 1]
            curve = data.ravel()
            if len(grid_array) != len(curve):
                continue
            pdp.append(
                {
                    "feature": feature,
                    "grid": [round(float(g), 5) for g in grid_array],
                    "values": [round(float(v), 5) for v in curve],
                }
            )
        except Exception:  # noqa: BLE001
            continue

    ice: list[dict] = []
    for feature in features[:2]:
        try:
            result = partial_dependence(model, test.X, features=[feature], kind="individual", grid_resolution=20)
            grid_values = getattr(result, "grid_values")
            individual = getattr(result, "individual")
            grid_array = np.asarray(grid_values[0]).ravel() if isinstance(grid_values, (list, tuple)) else np.asarray(grid_values).ravel()
            curves = np.asarray(individual[0]) if isinstance(individual, (list, tuple)) else np.asarray(individual)
            if curves.ndim == 1:
                curves = curves.reshape(1, -1)
            idx = np.unique(np.linspace(0, curves.shape[0] - 1, min(30, curves.shape[0])).astype(int))
            ice.append(
                {
                    "feature": feature,
                    "grid": [round(float(g), 5) for g in grid_array],
                    "curves": [[round(float(v), 5) for v in curves[i]] for i in idx],
                }
            )
        except Exception:  # noqa: BLE001
            continue

    return {"permutation": permutation, "pdp": pdp, "ice": ice, "method": "permutation importance + PDP + ICE (sklearn)"}


def _multicriteria_scores(results: dict, weights: dict) -> dict:
    """Puntuación ponderada por modelo (estabilidad y eficiencia normalizadas en [0,1])."""
    names = list(results)
    aps = {n: results[n]["val_metrics"]["average_precision"] for n in names}
    stabs: dict[str, float] = {}
    for n in names:
        cv_std = (results[n]["cv"].get("std") or {}).get("average_precision")
        stabs[n] = max(0.0, 1.0 - cv_std) if cv_std is not None else 0.5
    times = {n: results[n].get("timing", {}).get("train_seconds", 0.0) for n in names}
    max_t = max(times.values()) or 1.0
    effs = {n: max(0.0, 1.0 - times[n] / max_t) for n in names}
    ints = {n: INTERPRETABILITY.get(n, 0.5) for n in names}
    return {
        n: round(
            weights["ap"] * aps[n] + weights["stability"] * stabs[n] + weights["efficiency"] * effs[n] + weights["interpretability"] * ints[n],
            4,
        )
        for n in names
    }


def _error_analysis(model, test: Dataset) -> dict:
    """Análisis de errores del modelo seleccionado sobre la prueba (umbral 0,50)."""
    proba = model.predict_proba(test.X)[:, 1]
    pred = (proba >= 0.5).astype(int)
    y = np.asarray(test.y)
    errors = pred != y
    stations = test.groups.to_numpy()
    months = test.dates.dt.to_period("M").astype(str).to_numpy()
    by_station, by_month = {}, {}
    for st in np.unique(stations):
        m = stations == st
        if m.sum() >= 3:
            by_station[str(st)] = round(float(errors[m].mean()), 4)
    for mo in np.unique(months):
        m = months == mo
        if m.sum() >= 3:
            by_month[mo] = round(float(errors[m].mean()), 4)
    return {
        "n": int(len(y)),
        "n_errors": int(errors.sum()),
        "error_rate": round(float(errors.mean()), 4),
        "fn_rate": round(float(((pred == 0) & (y == 1)).mean()), 4),
        "fp_rate": round(float(((pred == 1) & (y == 0)).mean()), 4),
        "by_station_top": sorted(by_station.items(), key=lambda kv: -kv[1])[:5],
        "by_month_top": sorted(by_month.items(), key=lambda kv: -kv[1])[:5],
        "method": "errores del modelo seleccionado sobre la prueba (umbral 0,50)",
    }


def _lime_surrogate(model, x, train: Dataset, seed: int, n_perturb: int = 500) -> list[dict]:
    """Explicación local estilo LIME: perturba la muestra, pondera por proximidad y ajusta un Ridge."""
    from sklearn.linear_model import Ridge

    rng = np.random.default_rng(seed)
    feature_names = list(train.X.columns)
    x = np.asarray(x, dtype=float)
    std = train.X.std().to_numpy(dtype=float).copy()
    std[std == 0] = 1.0
    Xp = np.tile(x, (n_perturb, 1)) + rng.normal(0.0, std, size=(n_perturb, len(feature_names)))
    proba = model.predict_proba(Xp)[:, 1]
    dist = np.linalg.norm((Xp - x) / std, axis=1)
    sigma = 0.75 * np.sqrt(len(feature_names))
    w = np.sqrt(np.exp(-(dist ** 2) / (sigma ** 2)))
    ridge = Ridge(alpha=1.0).fit(Xp, proba, sample_weight=w)
    coef = ridge.coef_
    order = np.argsort(-np.abs(coef))[:5]
    return [
        {"feature": feature_names[i], "value": round(float(x[i]), 4), "coefficient": round(float(coef[i]), 5)}
        for i in order
    ]


def _interpretation(
    meta: dict, best: str, metrics: dict, mc: dict, bootstrap: dict, top_features: list[str], test_rows: int, test_positives: int, compare_name: str
) -> dict:
    mc_p = f"{mc['p_value']:.3f}" if mc["p_value"] is not None else "no calculable (sin casos discordantes)"
    return {
        "resumen": (
            f"El modelo seleccionado es {best} con AP = {metrics['average_precision']:.3f} y ROC-AUC = {metrics['roc_auc']:.3f} "
            f"sobre {test_rows} registros de prueba, {test_positives} de ellos con excedencia."
        ),
        "hallazgos": [
            f"Sensibilidad {metrics['recall']:.2f} y especificidad {metrics['specificity']:.2f} en el umbral 0,50.",
            f"McNemar ({compare_name} frente a la regresión logística): p = {mc_p} ({mc['n_discordant']} casos discordantes).",
            f"Diferencia de AP por bootstrap: {bootstrap['mean_difference']:+.3f} (IC 95 % {bootstrap['low']:+.3f} a {bootstrap['high']:+.3f})."
            if bootstrap["mean_difference"] is not None
            else "La diferencia de AP no pudo estimarse con este conjunto de prueba.",
            f"Variables con mayor contribución media al modelo XGBoost: {', '.join(top_features) if top_features else 'no disponibles'}.",
        ],
        "significado": (
            "La comparación usa la misma partición cronológica 70/15/15 para los modelos. La métrica principal "
            "es average precision porque las excedencias son poco frecuentes: accuracy sola sobreestimaría el desempeño."
        ),
        "limitaciones": [
            "El horizonte es el siguiente monitoreo (hasta dos meses); no es una predicción a largo plazo.",
            "Con datos sintéticos el resultado demuestra el funcionamiento del laboratorio, no la validez ambiental.",
            "El umbral 0,50 no incorpora el coste asimétrico de un falso negativo; se reporta F2 como referencia.",
        ],
    }


def test_note(meta: dict) -> str:
    return f"{meta.get('n_positives', 0)} positivos en {meta.get('n_rows', 0)} filas"
