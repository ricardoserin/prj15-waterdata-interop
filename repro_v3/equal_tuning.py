# -*- coding: utf-8 -*-
"""Ajuste igualitario: Optuna (30 ensayos, CV temporal 5x3 con purga) para LR, RF, LightGBM, SVM y MLP
en ambas particiones principales. XGBoost ya está ajustado (v3) y se compara.
Salida: _extras/recheck/equal_tuning_v3.json"""
import io
import json
import os
import sys

sys.path.insert(0, r"D:\Dev\prj15-interop-ambiental\_extras\pylibs")
sys.path.insert(0, r"D:\Dev\prj15-interop-ambiental\backend")
os.environ["DATABASE_URL"] = (
    "postgresql+psycopg://interop:cambie-esta-clave@localhost:5432/interop"
    "?options=-csearch_path%3Dverify_fon%2Cpublic"
)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

import optuna  # noqa: E402
optuna.logging.set_verbosity(optuna.logging.WARNING)

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import RandomForestClassifier
from sklearn.svm import SVC
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.impute import SimpleImputer
from sklearn.model_selection import TimeSeriesSplit
from sklearn.metrics import average_precision_score, roc_auc_score, balanced_accuracy_score, f1_score, recall_score, brier_score_loss
from lightgbm import LGBMClassifier
from sklearn.compose import ColumnTransformer

from app.db.session import SessionLocal
from app.ml.dataset import build

SEED = 20251107
N_TRIALS = 30


def confusion_metrics(y, p):
    pred = (p >= 0.5).astype(int)
    tp = int(((pred == 1) & (y == 1)).sum())
    fp = int(((pred == 1) & (y == 0)).sum())
    fn = int(((pred == 0) & (y == 1)).sum())
    tn = int(((pred == 0) & (y == 0)).sum())
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "recall": round(float(tp / max(tp + fn, 1)), 4),
            "specificity": round(float(tn / max(tn + fp, 1)), 4),
            "f1": round(float(2 * tp / max(2 * tp + fp + fn, 1)), 4),
            "balanced_accuracy": round(float(((tp / max(tp + fn, 1)) + (tn / max(tn + fp, 1))) / 2), 4)}


def month_folds(dates, targets, n_splits=5):
    months = dates.dt.to_period("M")
    month_ids = np.asarray(months.astype("int64"))
    uniq = np.unique(month_ids)
    n_months = len(uniq)
    cut = [round(n_months * (i + 1) / (n_splits + 1)) for i in range(n_splits)]
    folds = []
    for k in range(n_splits):
        train_m = uniq[:cut[k]]
        val_m = uniq[cut[k]:] if k == n_splits - 1 else uniq[cut[k]:cut[k + 1]]
        val = np.isin(month_ids, val_m)
        val_start = dates[val].min()
        train = np.isin(month_ids, train_m) & (targets < val_start)
        folds.append((np.where(train)[0], np.where(val)[0]))
    return folds


def inner_cv(X, y, dates, targets, n_splits=5):
    out = []
    for tr, va in month_folds(dates, targets, n_splits):
        if len(tr) > 10 and len(np.unique(y.iloc[va])) > 1:
            out.append((tr, va))
    return out


def suggest(trial, name):
    if name == "LR":
        return LogisticRegression(C=trial.suggest_float("C", 1e-3, 10, log=True),
                                  class_weight="balanced", max_iter=2000, random_state=SEED)
    if name == "RF":
        return RandomForestClassifier(n_estimators=trial.suggest_int("n_estimators", 100, 500),
                                      max_depth=trial.suggest_int("max_depth", 3, 15),
                                      min_samples_leaf=trial.suggest_int("min_samples_leaf", 1, 10),
                                      class_weight="balanced", n_jobs=1, random_state=SEED)
    if name == "LGBM":
        return LGBMClassifier(n_estimators=trial.suggest_int("n_estimators", 60, 400),
                              num_leaves=trial.suggest_int("num_leaves", 8, 64),
                              learning_rate=trial.suggest_float("learning_rate", 0.01, 0.2),
                              class_weight="balanced", n_jobs=1, random_state=SEED, verbosity=-1)
    if name == "SVM":
        return SVC(C=trial.suggest_float("C", 1e-2, 100, log=True),
                   gamma=trial.suggest_float("gamma", 1e-4, 1, log=True),
                   class_weight="balanced", probability=True, random_state=SEED)
    if name == "MLP":
        return MLPClassifier(hidden_layer_sizes=(trial.suggest_int("h1", 16, 128), trial.suggest_int("h2", 8, 64)),
                             alpha=trial.suggest_float("alpha", 1e-5, 1, log=True),
                             early_stopping=True, random_state=SEED, max_iter=2000)
    raise ValueError(name)


def objective(trial, name, X, y, dates, targets, folds):
    scores = []
    for tr, va in folds:
        clf = suggest(trial, name)
        pipe = Pipeline([("imputer", SimpleImputer(strategy="median")),
                         ("scaler", StandardScaler()),
                         ("clf", clf)])
        pipe.fit(X.iloc[tr], y.iloc[tr])
        p = pipe.predict_proba(X.iloc[va])[:, 1]
        scores.append(average_precision_score(y.iloc[va], p))
    scores = [s for s in scores if not np.isnan(s)]
    if not scores:
        return 0.0
    return float(np.mean(scores))


def main():
    out = {}
    for key, kwargs, cutoff in (("syn", {"origin": "synthetic"}, pd.Timestamp("2024-01-01")),
                                ("gem", {"source": "GEMSTAT", "threshold": 5.0}, pd.Timestamp("2020-01-01"))):
        with SessionLocal() as db:
            ds = build(db, split_cutoff=cutoff, **kwargs)
        train = ds.dates < cutoff
        Xtr = ds.X[train].reset_index(drop=True)
        ytr = ds.y[train].reset_index(drop=True)
        dtr = ds.dates[train].reset_index(drop=True)
        tgt = np.asarray(ds.target_dates[train])
        Xte = ds.X[~train].reset_index(drop=True)
        yte = ds.y[~train].reset_index(drop=True)
        folds = inner_cv(Xtr, ytr, dtr, tgt)
        print(f"[{key}] folds validos: {len(folds)}", flush=True)
        if not folds:
            print(f"[{key}] SIN PLIEGUES VÁLIDOS — omitido", flush=True)
            continue
        out[key] = {}
        for name in ("LR", "RF", "LGBM", "SVM", "MLP"):
            sampler = optuna.samplers.TPESampler(seed=SEED)
            study = optuna.create_study(direction="maximize", sampler=sampler)
            study.optimize(lambda trial: objective(trial, name, Xtr, ytr, dtr, tgt, folds),
                           n_trials=N_TRIALS, show_progress_bar=False)
            params = dict(study.best_params)
            clf = suggest_best(name, params)
            pipe = Pipeline([("imputer", SimpleImputer(strategy="median")),
                             ("scaler", StandardScaler()),
                             ("clf", clf)])
            pipe.fit(Xtr, ytr)
            p = pipe.predict_proba(Xte)[:, 1]
            m = {"params": params,
                 "average_precision": round(float(average_precision_score(yte, p)), 4),
                 "roc_auc": round(float(roc_auc_score(yte, p)), 4),
                 "brier": round(float(brier_score_loss(yte, p)), 4)}
            m.update(confusion_metrics(np.asarray(yte), p))
            out[key][name] = m
            print(f"[{key}] {name}: AP {m['average_precision']} AUC {m['roc_auc']} params {params}", flush=True)
    with open(r"D:\Dev\prj15-interop-ambiental\_extras\recheck\equal_tuning_v3.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print("guardado equal_tuning_v3.json")


def suggest_best(name, params):
    if name == "LR":
        return LogisticRegression(C=params["C"], class_weight="balanced", max_iter=2000, random_state=SEED)
    if name == "RF":
        return RandomForestClassifier(n_estimators=params["n_estimators"], max_depth=params["max_depth"],
                                      min_samples_leaf=params["min_samples_leaf"], class_weight="balanced",
                                      n_jobs=1, random_state=SEED)
    if name == "LGBM":
        return LGBMClassifier(n_estimators=params["n_estimators"], num_leaves=params["num_leaves"],
                              learning_rate=params["learning_rate"], class_weight="balanced",
                              n_jobs=1, random_state=SEED, verbosity=-1)
    if name == "SVM":
        return SVC(C=params["C"], gamma=params["gamma"], class_weight="balanced", probability=True, random_state=SEED)
    if name == "MLP":
        return MLPClassifier(hidden_layer_sizes=(params["h1"], params["h2"]), alpha=params["alpha"],
                             early_stopping=True, random_state=SEED, max_iter=2000)
    raise ValueError(name)


if __name__ == "__main__":
    main()
