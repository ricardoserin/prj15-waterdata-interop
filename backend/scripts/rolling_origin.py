#!/usr/bin/env python
"""Evaluación de origen móvil (rolling origin) con ventana de expansión — corrección FON-03.

Para cada año, entrena los métodos sobre todos los datos anteriores y evalúa en ese año.
XGBoost se re-ajusta con Optuna en cada año (parte 2 de FON-03) en lugar de fijar los
hiperparámetros del corte principal, lo que eliminaba el sesgo optimista.

Genera `robust_syn.json` y `robust_gem.json` con la clave `rolling` (una fila por año:
Persistencia, LR, RF, XGB, Voting y positivos) y el resumen (AP media, desviación,
rango medio y prueba de Friedman).

Uso (dentro del contenedor):  PYTHONPATH=/app python scripts/rolling_origin.py [--out-dir .]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd
from scipy import stats
from sklearn.ensemble import VotingClassifier
from sklearn.metrics import average_precision_score

from app.db.session import SessionLocal
from app.ml import training
from app.ml.dataset import build

SEED = 20251107          # semilla de modelos (artículo)
N_TRIALS = 8             # ensayos Optuna por pliegue (artículo)
SYNTHETIC_YEARS = [2020, 2021, 2022, 2023, 2024, 2025]
GEMSTAT_YEARS = [2017, 2018, 2019, 2021, 2022]

COLS = ["Persistencia", "LR", "RF", "XGB", "Voting"]
_SHORT = {"Regresión logística": "LR", "Bosque aleatorio": "RF", "XGBoost": "XGB", "Votación suave": "Voting"}


def _fit_methods(Xtr, ytr, ratio: float, xgb_params: dict) -> dict:
    """Ajusta los cuatro modelos; la persistencia no requiere ajuste (score = DBO5 actual)."""
    return {
        "Regresión logística": training._lr().fit(Xtr, ytr),
        "Bosque aleatorio": training._rf().fit(Xtr, ytr),
        "XGBoost": training._xgb(xgb_params, ratio).fit(Xtr, ytr),
        "Votación suave": VotingClassifier(
            [("lr", training._lr()), ("rf", training._rf()), ("xgb", training._xgb(xgb_params, ratio))],
            voting="soft",
        ).fit(Xtr, ytr),
    }


def rolling_origin(frame, years, seed: int = SEED, n_trials: int = N_TRIALS) -> list[dict]:
    rows: list[dict] = []
    for year in years:
        tr_mask = frame.dates.dt.year < year
        te_mask = frame.dates.dt.year == year
        if te_mask.sum() == 0:
            continue
        Xtr = frame.X[tr_mask].reset_index(drop=True)
        ytr = frame.y[tr_mask].reset_index(drop=True)
        Xte = frame.X[te_mask].reset_index(drop=True)
        yte = frame.y[te_mask].reset_index(drop=True)
        if ytr.nunique() < 2 or yte.nunique() < 2:
            continue
        ratio = float((ytr == 0).sum() / max((ytr == 1).sum(), 1))

        # FON-03 parte 2: re-ajuste de XGBoost por año con CV temporal (no se reutiliza el corte principal).
        opt = training._nested_optuna_xgb(
            Xtr, ytr, frame.groups[tr_mask].reset_index(drop=True), ratio, seed, n_trials=n_trials,
            dates=frame.dates[tr_mask].reset_index(drop=True),
        )
        methods = _fit_methods(Xtr, ytr, ratio, opt["best_params"])

        rec = {"year": int(year), "pos": int(yte.sum())}
        rec["Persistencia"] = round(float(average_precision_score(yte, Xte["DBO5"])), 4)
        for name, m in methods.items():
            rec[_SHORT[name]] = round(float(average_precision_score(yte, m.predict_proba(Xte)[:, 1])), 4)
        rows.append(rec)
    return rows


def summarize(rows: list[dict]) -> dict:
    frame = pd.DataFrame(rows)
    payload: dict = {"rolling": rows, "summary": {}}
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


def main(out_dir: str = ".") -> None:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    with SessionLocal() as db:
        syn = build(db, origin="synthetic")
        gem = build(db, source="GEMSTAT", threshold=5.0)

    for key, ds, years in (("syn", syn, SYNTHETIC_YEARS), ("gem", gem, GEMSTAT_YEARS)):
        rows = rolling_origin(ds, years)
        payload = summarize(rows)
        target = out / f"robust_{key}.json"
        target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        f = payload["summary"]["friedman"]
        print(f"{key}: {len(rows)} años · Friedman χ²={f['chi2']} p={f['p']} · {target}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", default=".")
    args = parser.parse_args()
    main(args.out_dir)
