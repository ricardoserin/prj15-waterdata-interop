# -*- coding: utf-8 -*-
"""R6 — sensibilidad del resultado principal al umbral GEMStat (4 y 6 mg/L), protocolo limpio.

Cierra la objeción «umbral elegido con la serie completa»: los modelos se re-ajustan por completo
con umbrales alternativos fijados por separado y se reporta la diferencia XGBoost vs. persistencia.
"""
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
from sklearn.metrics import average_precision_score

from app.db.session import SessionLocal
from app.ml import training
from app.ml.dataset import build

SEED = 20251107
N_TRIALS = 30
OUT = r"str(Path(__file__).resolve().parent / "outputs")\threshold_sensitivity_v3.json"


def set_njobs(obj):
    if hasattr(obj, "n_jobs"):
        obj.n_jobs = 1
    if hasattr(obj, "estimators"):
        for _n, e in obj.estimators:
            set_njobs(e)
    if hasattr(obj, "final_estimator"):
        set_njobs(obj.final_estimator)
    if hasattr(obj, "steps"):
        for _n, s in obj.steps:
            set_njobs(s)


def run_threshold(threshold):
    cutoff = pd.Timestamp("2020-01-01")
    with SessionLocal() as db:
        ds = build(db, source="GEMSTAT", threshold=threshold, split_cutoff=cutoff)
    train = ds.dates < cutoff
    Xtr = ds.X[train].reset_index(drop=True)
    ytr = ds.y[train].reset_index(drop=True)
    dtr = ds.dates[train].reset_index(drop=True)
    Xte = ds.X[~train].reset_index(drop=True)
    yte = ds.y[~train].reset_index(drop=True)
    gte = np.asarray(ds.groups[~train].reset_index(drop=True))
    print(f"[thr={threshold}] train {len(ytr)}/{int(ytr.sum())} test {len(yte)}/{int(yte.sum())}", flush=True)
    ratio = float((ytr == 0).sum() / max((ytr == 1).sum(), 1))
    opt = training._nested_optuna_xgb(Xtr, ytr, ds.groups[train].reset_index(drop=True), ratio, SEED, n_trials=N_TRIALS, dates=dtr)
    params = opt["best_params"]
    print(f"[thr={threshold}] XGB params: {params}", flush=True)
    model = training._xgb(params, ratio).fit(Xtr, ytr)
    p_xgb = model.predict_proba(Xte)[:, 1]
    ap_xgb = average_precision_score(yte, p_xgb)
    ap_pers = average_precision_score(yte, np.asarray(Xte["DBO5"]))
    # bootstrap agrupado de la diferencia
    rng = np.random.default_rng(SEED)
    stations = np.unique(gte)
    diffs = []
    for _ in range(2000):
        pick = rng.choice(stations, size=len(stations), replace=True)
        mask = np.isin(gte, pick)
        if len(np.unique(yte[mask])) < 2:
            continue
        diffs.append(average_precision_score(yte[mask], p_xgb[mask]) - average_precision_score(yte[mask], np.asarray(Xte["DBO5"])[mask]))
    diffs = np.array(diffs)
    print(f"[thr={threshold}] AP XGB {ap_xgb:.4f} vs Pers {ap_pers:.4f}; Δ puntual {ap_xgb - ap_pers:.4f}; "
          f"bootstrap {diffs.mean():.4f} [{np.percentile(diffs, 2.5):.4f}; {np.percentile(diffs, 97.5):.4f}]", flush=True)
    return {
        "threshold": threshold,
        "n_test": int(len(yte)),
        "positives": int(yte.sum()),
        "prevalence": round(float(yte.mean()), 4),
        "ap_xgb": round(float(ap_xgb), 4),
        "ap_persistence": round(float(ap_pers), 4),
        "diff_punctual": round(float(ap_xgb - ap_pers), 4),
        "diff_bootstrap_mean": round(float(diffs.mean()), 4),
        "diff_ci": [round(float(np.percentile(diffs, 2.5)), 4), round(float(np.percentile(diffs, 97.5)), 4)],
        "xgb_params": params,
    }


def main():
    results = []
    for thr in (4.0, 6.0):
        results.append(run_threshold(thr))
    payload = {"protocol": "limpio v3, Optuna 30 ensayos, corte 2020-01-01", "results": results,
               "nota": "el umbral de 5 mg/L del manuscrito se contrasta con 4 y 6 mg/L re-ajustando los modelos"}
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print("guardado:", OUT)


if __name__ == "__main__":
    main()
