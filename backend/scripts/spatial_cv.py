#!/usr/bin/env python
"""Validación cruzada espacial (por estación) para la columna «Por estación» de la Tabla 8.

GroupKFold(5, grupos=estación), sin orden temporal. XGBoost reutiliza los mejores
parámetros del ajuste anidado temporal (corrección FON-03). Persistencia = AP del valor
actual de DBO5. Genera spatial_syn.json y spatial_gem.json.

Uso (dentro del contenedor):  PYTHONPATH=/app python scripts/spatial_cv.py [--out-dir .]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import VotingClassifier
from sklearn.metrics import average_precision_score
from sklearn.model_selection import GroupKFold

from app.db.session import SessionLocal
from app.ml import training
from app.ml.dataset import build

SEED = 20251107
N_TRIALS = 8
COLS = ["Persistencia", "LR", "RF", "XGB", "Voting"]


def _fit_methods(Xtr, ytr, ratio: float, xgb_params: dict) -> dict:
    return {
        "LR": training._lr().fit(Xtr, ytr),
        "RF": training._rf().fit(Xtr, ytr),
        "XGB": training._xgb(xgb_params, ratio).fit(Xtr, ytr),
        "Voting": VotingClassifier(
            [("lr", training._lr()), ("rf", training._rf()), ("xgb", training._xgb(xgb_params, ratio))],
            voting="soft",
        ).fit(Xtr, ytr),
    }


def spatial_cv(frame, seed: int = SEED, n_trials: int = N_TRIALS) -> dict:
    ratio_full = float((frame.y == 0).sum() / max((frame.y == 1).sum(), 1))
    opt = training._nested_optuna_xgb(
        frame.X, frame.y, frame.groups, ratio_full, seed, n_trials=n_trials, dates=frame.dates
    )
    xgb_params = opt["best_params"]

    groups = np.asarray(frame.groups)
    n_groups = int(len(np.unique(groups)))
    n_splits = max(2, min(5, n_groups))
    splitter = GroupKFold(n_splits=n_splits)

    folds: list[dict] = []
    scores = {c: [] for c in COLS}
    for tr_idx, va_idx in splitter.split(frame.X, frame.y, groups=groups):
        Xtr = frame.X.iloc[tr_idx].reset_index(drop=True)
        ytr = frame.y.iloc[tr_idx].reset_index(drop=True)
        Xva = frame.X.iloc[va_idx].reset_index(drop=True)
        yva = frame.y.iloc[va_idx].reset_index(drop=True)
        if ytr.nunique() < 2 or yva.nunique() < 2:
            continue
        ratio = float((ytr == 0).sum() / max((ytr == 1).sum(), 1))
        m = _fit_methods(Xtr, ytr, ratio, xgb_params)
        scores["Persistencia"].append(float(average_precision_score(yva, Xva["DBO5"])))
        scores["LR"].append(float(average_precision_score(yva, m["LR"].predict_proba(Xva)[:, 1])))
        scores["RF"].append(float(average_precision_score(yva, m["RF"].predict_proba(Xva)[:, 1])))
        scores["XGB"].append(float(average_precision_score(yva, m["XGB"].predict_proba(Xva)[:, 1])))
        scores["Voting"].append(float(average_precision_score(yva, m["Voting"].predict_proba(Xva)[:, 1])))
        folds.append({"fold": len(folds) + 1, "pos": int(yva.sum()), **{c: round(scores[c][-1], 4) for c in COLS}})

    summary = {}
    for c in COLS:
        arr = np.array(scores[c])
        summary[c] = {
            "mean": round(float(arr.mean()), 4),
            "std": round(float(arr.std(ddof=1)), 4) if len(arr) > 1 else 0.0,
            "folds": int(len(arr)),
        }
    return {"folds": folds, "summary": summary, "n_splits": n_splits, "method": "GroupKFold(grupos=estación)"}


def main(out_dir: str = ".") -> None:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    with SessionLocal() as db:
        syn = build(db, origin="synthetic")
        gem = build(db, source="GEMSTAT", threshold=5.0)

    for key, ds in (("syn", syn), ("gem", gem)):
        payload = spatial_cv(ds)
        target = out / f"spatial_{key}.json"
        target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"{key}: {payload['n_splits']} pliegues · folds={len(payload['folds'])} · {target}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", default=".")
    args = parser.parse_args()
    main(args.out_dir)
