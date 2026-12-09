# -*- coding: utf-8 -*-
"""R23b — re-evaluación reproducible bit a bit con el código depositado (build_models + RANDOM_STATE actual).
Salida: _extras/recheck/models_v23_{syn,gem}.json"""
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

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score, brier_score_loss

from app.db.session import SessionLocal
from app.ml import training
from app.ml.dataset import build

R = r"D:\Dev\prj15-interop-ambiental\_extras\recheck"
SEED = 20251107


def clustered_diff(y, s_a, s_b, groups, n=2000, seed=SEED):
    rng = np.random.default_rng(seed)
    stations = np.unique(groups)
    diffs = []
    for _ in range(n):
        pick = rng.choice(stations, size=len(stations), replace=True)
        mask = np.isin(groups, pick)
        if len(np.unique(y[mask])) < 2:
            continue
        diffs.append(average_precision_score(y[mask], s_a[mask]) -
                     average_precision_score(y[mask], s_b[mask]))
    d = np.array(diffs)
    return round(float(d.mean()), 4), [round(float(np.percentile(d, 2.5)), 4), round(float(np.percentile(d, 97.5)), 4)]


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


def main():
    for key, kwargs, cutoff in (("syn", {"origin": "synthetic"}, pd.Timestamp("2024-01-01")),
                                ("gem", {"source": "GEMSTAT", "threshold": 5.0}, pd.Timestamp("2020-01-01"))):
        m = json.load(open(f"{R}\\main_v3_{key}.json", encoding="utf-8"))
        params = m["xgb_params"]
        with SessionLocal() as db:
            ds = build(db, split_cutoff=cutoff, **kwargs)
        train = ds.dates < cutoff
        Xtr = ds.X[train].reset_index(drop=True)
        ytr = ds.y[train].reset_index(drop=True)
        Xte = ds.X[~train].reset_index(drop=True)
        yte = np.asarray(ds.y[~train].reset_index(drop=True))
        gte = np.asarray(ds.groups[~train].reset_index(drop=True))
        ratio = float((ytr == 0).sum() / max((ytr == 1).sum(), 1))
        models = training.build_models(params, ratio, seed=SEED)

        def set_njobs(obj):
            if hasattr(obj, "n_jobs"):
                try:
                    obj.n_jobs = 1
                except Exception:
                    pass
            if hasattr(obj, "estimators"):
                for _n, e in obj.estimators:
                    set_njobs(e)
            if hasattr(obj, "final_estimator"):
                set_njobs(obj.final_estimator)
            if hasattr(obj, "steps"):
                for _n, s in obj.steps:
                    set_njobs(s)

        for fitted in models.values():
            set_njobs(fitted)
        out = {"models": {}, "pairs": {}}
        probas = {}
        for name, fitted in models.items():
            fitted.fit(Xtr, ytr)
            p = fitted.predict_proba(Xte)[:, 1]
            probas[name] = p
            ap = average_precision_score(yte, p)
            out["models"][name] = {
                "average_precision": round(float(ap), 4),
                "roc_auc": round(float(roc_auc_score(yte, p)), 4),
                "brier": round(float(brier_score_loss(yte, p)), 4),
            }
            out["models"][name].update(confusion_metrics(yte, p))
            print(f"[{key}] {name}: AP {ap:.4f}", flush=True)
        pers = np.asarray(Xte["DBO5"])
        for other in ("Regresión logística", "Random Forest"):
            if other in probas:
                d, ci = clustered_diff(yte, probas["XGBoost"], probas[other], gte)
                out["pairs"][f"XGBoost vs {other}"] = {"mean": d, "ci": ci}
        d, ci = clustered_diff(yte, probas["XGBoost"], pers, gte)
        out["pairs"]["XGBoost vs Persistencia"] = {"mean": d, "ci": ci}
        out["mcnemar_xgb_lr"] = training._mc_nemar(yte, probas["XGBoost"], probas["Regresión logística"])
        out["delong_xgb_rf"] = training._delong(yte, probas["XGBoost"], probas["Random Forest"])
        print(f"[{key}] pares: {out['pairs']}", flush=True)
        with open(f"{R}\\models_v23_{key}.json", "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
    print("guardado models_v23_*")


if __name__ == "__main__":
    main()
