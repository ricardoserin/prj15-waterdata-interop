# -*- coding: utf-8 -*-
"""Origen móvil v3 (protocolo limpio): por cada año, build con split_cutoff = 01-01 del año
(purga de etiquetas que cruzan el corte + preprocesamiento solo con entrenamiento) y Optuna 30 ensayos.

Salida: _extras/recheck/robust_v3_{syn,gem}.json
"""
from __future__ import annotations

import io
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, r"D:\Dev\prj15-interop-ambiental\_extras\pylibs")
sys.path.insert(0, r"D:\Dev\prj15-interop-ambiental\backend")

os.environ["DATABASE_URL"] = (
    "postgresql+psycopg://interop:cambie-esta-clave@localhost:5432/interop"
    "?options=-csearch_path%3Dverify_fon%2Cpublic"
)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

import optuna  # noqa: E402

optuna.logging.set_verbosity(optuna.logging.WARNING)

import pandas as pd  # noqa: E402
from scipy import stats  # noqa: E402
from sklearn.ensemble import VotingClassifier  # noqa: E402
from sklearn.metrics import average_precision_score  # noqa: E402

from app.db.session import SessionLocal  # noqa: E402
from app.ml import training  # noqa: E402
from app.ml.dataset import build  # noqa: E402

OUT = Path(r"str(Path(__file__).resolve().parent / "outputs")")
SEED = 20251107
N_TRIALS = 30
YEARS = {"syn": [2020, 2021, 2022, 2023, 2024, 2025],
         "gem": [2017, 2018, 2019, 2021, 2022, 2023]}
COLS = ["Persistencia", "LR", "RF", "XGB", "Voting"]
_SHORT = {"Regresión logística": "LR", "Bosque aleatorio": "RF", "XGBoost": "XGB", "Votación suave": "Voting"}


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


def patch():
    for name in ("_lr", "_rf", "_xgb", "_lgb", "_svm", "_mlp"):
        orig = getattr(training, name)

        def make(orig_fn):
            def patched(*a, **k):
                m = orig_fn(*a, **k)
                set_njobs(m)
                return m

            return patched

        setattr(training, name, make(orig))


def run_year(key, frame, year, cutoff):
    tr_mask = frame.dates < cutoff
    te_mask = frame.dates.dt.year == year
    Xtr = frame.X[tr_mask].reset_index(drop=True)
    ytr = frame.y[tr_mask].reset_index(drop=True)
    gtr = frame.groups[tr_mask].reset_index(drop=True)
    dtr = frame.dates[tr_mask].reset_index(drop=True)
    Xte = frame.X[te_mask].reset_index(drop=True)
    yte = frame.y[te_mask].reset_index(drop=True)
    if ytr.nunique() < 2 or yte.nunique() < 2:
        return None
    ratio = float((ytr == 0).sum() / max((ytr == 1).sum(), 1))
    opt = training._nested_optuna_xgb(Xtr, ytr, gtr, ratio, SEED, n_trials=N_TRIALS, dates=dtr)
    methods = {
        "Regresión logística": training._lr().fit(Xtr, ytr),
        "Bosque aleatorio": training._rf().fit(Xtr, ytr),
        "XGBoost": training._xgb(opt["best_params"], ratio).fit(Xtr, ytr),
        "Votación suave": VotingClassifier(
            [("lr", training._lr()), ("rf", training._rf()), ("xgb", training._xgb(opt["best_params"], ratio))],
            voting="soft",
        ).fit(Xtr, ytr),
    }
    rec = {"year": int(year), "pos": int(yte.sum())}
    rec["Persistencia"] = round(float(average_precision_score(yte, Xte["DBO5"])), 4)
    for name, m in methods.items():
        rec[_SHORT[name]] = round(float(average_precision_score(yte, m.predict_proba(Xte)[:, 1])), 4)
    return rec


def summarize(rows):
    frame = pd.DataFrame(rows)
    payload = {"rolling": rows, "summary": {}}
    for c in COLS:
        payload["summary"][c] = {
            "mean": round(float(frame[c].mean()), 4),
            "std": round(float(frame[c].std(ddof=1)), 4),
        }
    mean_rank = frame[COLS].rank(axis=1, ascending=False).mean()
    for c in COLS:
        payload["summary"][c]["mean_rank"] = round(float(mean_rank[c]), 2)
    chi2, p = stats.friedmanchisquare(*[frame[c].to_numpy() for c in COLS])
    payload["summary"]["friedman"] = {"chi2": round(float(chi2), 4), "p": round(float(p), 4),
                                      "years": int(len(frame)), "models": len(COLS)}
    return payload


def main():
    patch()
    with SessionLocal() as db:
        pass  # build por año para aplicar purga y preprocesamiento por pliegue
    for key, years in YEARS.items():
        rows = []
        for year in years:
            cutoff = pd.Timestamp(year, 1, 1)
            with SessionLocal() as db:
                if key == "syn":
                    frame = build(db, origin="synthetic", split_cutoff=cutoff)
                else:
                    frame = build(db, source="GEMSTAT", threshold=5.0, split_cutoff=cutoff)
            rec = run_year(key, frame, year, cutoff)
            if rec is not None:
                rows.append(rec)
                print(f"{key} {year}: {rec}", flush=True)
        payload = summarize(rows)
        out = OUT / f"robust_v3_{key}.json"
        out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"{key}: {len(rows)} años guardados -> {out}", flush=True)
        print(json.dumps(payload["summary"], ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
