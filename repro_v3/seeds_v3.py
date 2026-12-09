# -*- coding: utf-8 -*-
"""R19a — Multi-semilla de la partición principal (XGBoost, protocolo principal v3).
Salida: _extras/recheck/seeds_v3.json"""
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
from sklearn.metrics import average_precision_score, roc_auc_score, brier_score_loss

from sklearn.pipeline import Pipeline
from sklearn.impute import SimpleImputer
from xgboost import XGBClassifier

from app.db.session import SessionLocal
from app.ml import training, specs
from app.ml.dataset import build

N_TRIALS = 30
SEEDS = (20251107, 20251108, 20251109)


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
        Xte = ds.X[~train].reset_index(drop=True)
        yte = ds.y[~train].reset_index(drop=True)
        ratio = float((ytr == 0).sum() / max((ytr == 1).sum(), 1))
        out[key] = []
        for seed in SEEDS:
            opt = training._nested_optuna_xgb(Xtr, ytr, ds.groups[train].reset_index(drop=True), ratio,
                                              seed, n_trials=N_TRIALS, dates=dtr)
            params = opt["best_params"]
            p = {**specs.defaults("XGBoost"), **params}
            model = Pipeline([("imp", SimpleImputer(strategy="median")),
                              ("clf", XGBClassifier(**p, scale_pos_weight=ratio, eval_metric="logloss",
                                                    n_jobs=2, random_state=seed))]).fit(Xtr, ytr)
            p = model.predict_proba(Xte)[:, 1]
            ap = average_precision_score(yte, p)
            out[key].append({"seed": seed, "params": params,
                             "ap": round(float(ap), 4),
                             "auc": round(float(roc_auc_score(yte, p)), 4),
                             "brier": round(float(brier_score_loss(yte, p)), 4)})
            print(f"[{key}] seed {seed}: AP {ap:.4f} AUC {out[key][-1]['auc']}", flush=True)
    with open(r"D:\Dev\prj15-interop-ambiental\_extras\recheck\seeds_v3.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print("guardado seeds_v3.json")


if __name__ == "__main__":
    main()
