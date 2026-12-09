# -*- coding: utf-8 -*-
"""R10b — CV anidada corregida v3: pliegues externos por mes + purga por pliegue + Optuna interno
por mes con guarda de clase única. Sin depender de training.py (evita el crash de log_loss)."""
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
from sklearn.metrics import average_precision_score, roc_auc_score, balanced_accuracy_score
from xgboost import XGBClassifier

from app.db.session import SessionLocal
from app.ml.dataset import build

SEED = 20251107
N_TRIALS = 30
N_INNER = 3


def month_folds(dates, targets, n_splits):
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


def objective(trial, X, y, inner_folds):
    params = {
        "n_estimators": trial.suggest_int("n_estimators", 60, 400),
        "max_depth": trial.suggest_int("max_depth", 3, 8),
        "learning_rate": trial.suggest_float("learning_rate", 0.01, 0.2),
        "subsample": trial.suggest_float("subsample", 0.6, 1.0),
        "colsample_bytree": trial.suggest_float("colsample_bytree", 0.6, 1.0),
        "min_child_weight": trial.suggest_int("min_child_weight", 1, 10),
        "n_jobs": 1,
        "random_state": SEED,
        "tree_method": "hist",
    }
    scores = []
    for tr, va in inner_folds:
        Xtr = X.iloc[tr]; ytr = y.iloc[tr]
        Xva = X.iloc[va]; yva = y.iloc[va]
        if len(np.unique(yva)) < 2:
            scores.append(np.nan)
            continue
        m = XGBClassifier(**params).fit(Xtr, ytr)
        p = m.predict_proba(Xva)[:, 1]
        scores.append(average_precision_score(yva, p))
    scores = [s for s in scores if not np.isnan(s)]
    if not scores:
        return 0.0
    return float(np.mean(scores))


def run_fold(X, y, dates, targets, groups, tr, va):
    Xtr = X.iloc[tr].reset_index(drop=True)
    ytr = y.iloc[tr].reset_index(drop=True)
    dtr = dates.iloc[tr].reset_index(drop=True)
    Xva = X.iloc[va].reset_index(drop=True)
    yva = y.iloc[va].reset_index(drop=True)
    inner = month_folds(dtr, np.asarray(targets[tr]), N_INNER)
    sampler = optuna.samplers.TPESampler(seed=SEED)
    study = optuna.create_study(direction="maximize", sampler=sampler)
    study.optimize(lambda trial: objective(trial, Xtr, ytr, inner), n_trials=N_TRIALS, show_progress_bar=False)
    params = dict(study.best_params)
    params.update({"n_jobs": 1, "random_state": SEED, "tree_method": "hist"})
    m = XGBClassifier(**params).fit(Xtr, ytr)
    p = m.predict_proba(Xva)[:, 1]
    return {
        "params": params,
        "average_precision": round(float(average_precision_score(yva, p)), 4),
        "roc_auc": round(float(roc_auc_score(yva, p)), 4),
        "balanced_accuracy": round(float(balanced_accuracy_score(yva, (p >= 0.5).astype(int))), 4),
        "n_train": int(len(tr)),
        "n_val": int(len(va)),
        "n_pos_val": int(yva.sum()),
    }


def main():
    out = {}
    for key, kwargs, cutoff in (("syn", {"origin": "synthetic"}, pd.Timestamp("2024-01-01")),
                                ("gem", {"source": "GEMSTAT", "threshold": 5.0}, pd.Timestamp("2020-01-01"))):
        with SessionLocal() as db:
            ds = build(db, split_cutoff=cutoff, **kwargs)
        train = ds.dates < cutoff
        X = ds.X[train].reset_index(drop=True)
        y = ds.y[train].reset_index(drop=True)
        dates = ds.dates[train].reset_index(drop=True)
        targets = np.asarray(ds.target_dates[train])
        folds = month_folds(dates, targets, 5)
        results = []
        for k, (tr, va) in enumerate(folds):
            print(f"[{key}] pliegue {k+1}: train {len(tr)}, val {len(va)} "
                  f"({dates.iloc[va].min():%Y-%m-%d} a {dates.iloc[va].max():%Y-%m-%d})", flush=True)
            r = run_fold(X, y, dates, targets, np.asarray(ds.groups[train]), tr, va)
            r["fold"] = k + 1
            r["val_start"] = dates.iloc[va].min().strftime("%Y-%m-%d")
            r["val_end"] = dates.iloc[va].max().strftime("%Y-%m-%d")
            results.append(r)
            print(f"   AP {r['average_precision']} AUC {r['roc_auc']} bal {r['balanced_accuracy']}", flush=True)
        out[key] = results
    with open(r"D:\Dev\prj15-interop-ambiental\_extras\recheck\nested_cv_v3b.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print("guardado nested_cv_v3b.json")


if __name__ == "__main__":
    main()
