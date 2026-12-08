# -*- coding: utf-8 -*-
"""Re-ejecución v3 (protocolo limpio, FON-01): purga temporal + preprocesamiento solo en
entrenamiento + Optuna con presupuesto real (30 ensayos/pliegue, TPE activo tras 10 aleatorios).

Salida: _extras/recheck/main_v3_{syn,gem}.json y baselines_fixed_v3_*.json
"""
from __future__ import annotations

import io
import json
import os
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, r"D:\Dev\prj15-interop-ambiental\_extras\pylibs")
sys.path.insert(0, r"D:\Dev\prj15-interop-ambiental\backend")

os.environ["DATABASE_URL"] = (
    "postgresql+psycopg://interop:cambie-esta-clave@localhost:5432/interop"
    "?options=-csearch_path%3Dverify_fon%2Cpublic"
)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

import numpy as np
from sklearn.metrics import average_precision_score, roc_auc_score

from app.db.session import SessionLocal
from app.ml import training
from app.ml.dataset import build

import optuna  # noqa: E402

optuna.logging.set_verbosity(optuna.logging.WARNING)

OUT = Path(r"str(Path(__file__).resolve().parent / "outputs")")
OUT.mkdir(parents=True, exist_ok=True)

SEED = 20251107
N_TRIALS = 30  # presupuesto real: TPE modela tras 10 ensayos aleatorios iniciales
CUT_SYN = datetime(2024, 1, 1)
CUT_GEM = datetime(2020, 1, 1)


def clustered_ci(y, score, groups, n=2000, seed=SEED, metric_fn=None):
    y = np.asarray(y)
    score = np.asarray(score)
    groups = np.asarray(groups)
    rng = np.random.default_rng(seed)
    stations = np.unique(groups)
    vals = []
    for _ in range(n):
        pick = rng.choice(stations, size=len(stations), replace=True)
        mask = np.isin(groups, pick)
        if len(np.unique(y[mask])) < 2:
            continue
        vals.append(metric_fn(y[mask], score[mask]))
    vals = np.array(vals)
    return {"mean": round(float(vals.mean()), 4), "low": round(float(np.percentile(vals, 2.5)), 4),
            "high": round(float(np.percentile(vals, 97.5)), 4), "n": int(len(vals))}


def clustered_diff(y, s_a, s_b, groups, n=2000, seed=SEED):
    def _diff(yt, sa, sb):
        return average_precision_score(yt, sa) - average_precision_score(yt, sb)

    y = np.asarray(y)
    s_a = np.asarray(s_a)
    s_b = np.asarray(s_b)
    groups = np.asarray(groups)
    rng = np.random.default_rng(seed)
    stations = np.unique(groups)
    vals = []
    for _ in range(n):
        pick = rng.choice(stations, size=len(stations), replace=True)
        mask = np.isin(groups, pick)
        if len(np.unique(y[mask])) < 2:
            continue
        vals.append(_diff(y[mask], s_a[mask], s_b[mask]))
    vals = np.array(vals)
    return {"mean_difference": round(float(vals.mean()), 4),
            "low": round(float(np.percentile(vals, 2.5)), 4),
            "high": round(float(np.percentile(vals, 97.5)), 4), "n": int(len(vals))}


def baseline_metrics(y, score, groups):
    y = np.asarray(y)
    score = np.asarray(score)
    return {
        "ap": round(float(average_precision_score(y, score)), 4),
        "auc": round(float(roc_auc_score(y, score)), 4),
        "ap_ci": clustered_ci(y, score, groups, n=2000, metric_fn=average_precision_score),
        "auc_ci": clustered_ci(y, score, groups, n=2000, metric_fn=roc_auc_score),
    }


def set_njobs(obj):
    if hasattr(obj, "n_jobs"):
        obj.n_jobs = 1
    if hasattr(obj, "estimators"):
        for _name, e in obj.estimators:
            set_njobs(e)
    if hasattr(obj, "final_estimator"):
        set_njobs(obj.final_estimator)
    if hasattr(obj, "steps"):
        for _name, s in obj.steps:
            set_njobs(s)


def run_one(key: str, ds, cutoff: datetime) -> dict:
    train_mask = ds.dates < cutoff
    test_mask = ~train_mask
    Xtr = ds.X[train_mask].reset_index(drop=True)
    ytr = ds.y[train_mask].reset_index(drop=True)
    gtr = ds.groups[train_mask].reset_index(drop=True)
    dtr = ds.dates[train_mask].reset_index(drop=True)
    Xte = ds.X[test_mask].reset_index(drop=True)
    yte = ds.y[test_mask].reset_index(drop=True)
    gte = ds.groups[test_mask].reset_index(drop=True)
    dte = ds.dates[test_mask].reset_index(drop=True)

    print(f"[{key}] train n={len(ytr)} pos={int(ytr.sum())} | test n={len(yte)} pos={int(yte.sum())} "
          f"| test {dte.min().date()}..{dte.max().date()}", flush=True)

    ratio = float((ytr == 0).sum() / max((ytr == 1).sum(), 1))
    opt = training._nested_optuna_xgb(Xtr, ytr, gtr, ratio, SEED, n_trials=N_TRIALS, dates=dtr)
    params = opt["best_params"]
    print(f"[{key}] XGB best params: {params}", flush=True)

    models = training.build_models(params, ratio, seed=SEED)
    for _name, _model in models.items():
        set_njobs(_model)
    results = {}
    fitted = {}
    probas = {}
    g_arr = np.asarray(gte)
    for name, model in models.items():
        model.fit(Xtr, ytr)
        fitted[name] = model
        proba = model.predict_proba(Xte)[:, 1]
        probas[name] = proba
        metrics = training.evaluate(yte, proba)
        metrics.pop("proba", None)
        metrics["ap_ci"] = clustered_ci(np.asarray(yte), proba, g_arr, n=2000, metric_fn=average_precision_score)
        metrics["auc_ci"] = clustered_ci(np.asarray(yte), proba, g_arr, n=2000, metric_fn=roc_auc_score)
        results[name] = metrics
        print(f"[{key}] {name}: AP={metrics['average_precision']} AUC={metrics['roc_auc']}", flush=True)

    y = np.asarray(yte)
    roll3 = np.asarray(Xte["roll3"]).copy()
    if np.isnan(roll3).any():
        med = float(Xtr["roll3"].median())
        roll3[np.isnan(roll3)] = med
        print(f"[{key}] roll3 NaN imputados con mediana de entrenamiento ({med:.3f})", flush=True)
    baselines = {
        "Persistencia (línea base)": baseline_metrics(y, np.asarray(Xte["DBO5"]), g_arr),
        "Persistencia media móvil 3 meses": baseline_metrics(y, roll3, g_arr),
    }
    tr_rate = ytr.groupby(gtr).mean()
    clim = gte.map(tr_rate).fillna(0.0).to_numpy()
    baselines["Climatología por estación"] = baseline_metrics(y, clim, g_arr)

    p_xgb = fitted["XGBoost"].predict_proba(Xte)[:, 1]
    p_lr = fitted["Regresión logística"].predict_proba(Xte)[:, 1]
    p_rf = fitted["Random Forest"].predict_proba(Xte)[:, 1]
    p_vot = fitted["Híbrido A · soft voting"].predict_proba(Xte)[:, 1]
    p_stk = fitted["Híbrido B · stacking"].predict_proba(Xte)[:, 1]
    pairs = {
        "XGBoost vs Persistencia": clustered_diff(y, p_xgb, np.asarray(Xte["DBO5"]), g_arr),
        "XGBoost vs Regresión logística": clustered_diff(y, p_xgb, p_lr, g_arr),
        "Votación suave vs Persistencia": clustered_diff(y, p_vot, np.asarray(Xte["DBO5"]), g_arr),
        "Apilamiento vs Persistencia": clustered_diff(y, p_stk, np.asarray(Xte["DBO5"]), g_arr),
    }
    delong = training._delong(y, p_xgb, p_rf)
    if delong:
        delong["comparison"] = "XGBoost vs Random Forest"
    mcnemar = training._mc_nemar(y, p_xgb, p_lr)

    lr = fitted["Regresión logística"]
    coefs = lr.named_steps["clf"].coef_.ravel()
    names = list(Xte.columns)
    lr_coef = sorted(({"feature": str(n), "coef": round(float(c), 4)} for n, c in zip(names, coefs)),
                     key=lambda d: -abs(d["coef"]))[:8]

    return {
        "dataset": ds.meta,
        "cutoff": cutoff.date().isoformat(),
        "split": {
            "train_rows": int(len(ytr)), "train_positives": int(ytr.sum()),
            "test_rows": int(len(yte)), "test_positives": int(yte.sum()),
            "test_period": [dte.min().isoformat(), dte.max().isoformat()],
            "test_stations": int(gte.nunique()),
        },
        "models": results,
        "xgb_params": params,
        "baselines": baselines,
        "pairs": pairs,
        "delong": delong,
        "mcnemar": mcnemar,
        "lr_std_coefs": lr_coef,
        "probas": {k: v.tolist() for k, v in probas.items()},
        "method_ci": "bootstrap agrupado por estación (2,000 remuestreos)",
        "seed": SEED,
        "protocol": "limpio v3: purga de etiquetas >= corte + preprocesamiento solo en entrenamiento + Optuna 30 ensayos",
    }


def main():
    with SessionLocal() as db:
        syn = build(db, origin="synthetic", split_cutoff=CUT_SYN)
        gem = build(db, source="GEMSTAT", threshold=5.0, split_cutoff=CUT_GEM)
    for key, ds, cut in (("syn", syn, CUT_SYN), ("gem", gem, CUT_GEM)):
        payload = run_one(key, ds, cut)
        (OUT / f"main_v3_{key}.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[{key}] guardado", flush=True)


if __name__ == "__main__":
    main()
