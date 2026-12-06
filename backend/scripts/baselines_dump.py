#!/usr/bin/env python
"""Recalcula las líneas base (Persistencia y Climatología por estación) en el split temporal.

Persistencia: AP del valor actual de DBO5 (score = DBO5).
Climatología por estación: AP de la tasa histórica de excedencia de cada estación en entrenamiento.

Uso (dentro del contenedor):  PYTHONPATH=/app python scripts/baselines_dump.py [--out-dir .]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from sklearn.metrics import average_precision_score, roc_auc_score

from app.db.session import SessionLocal
from app.ml import training
from app.ml.dataset import build


def main(out_dir: str = ".") -> None:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    with SessionLocal() as db:
        syn = build(db, origin="synthetic")
        gem = build(db, source="GEMSTAT", threshold=5.0)

    for key, ds in (("syn", syn), ("gem", gem)):
        train, _val, test = ds.split_train_val_test()
        y = np.asarray(test.y)
        dbo5 = np.asarray(test.X["DBO5"])

        pers = {
            "ap": round(float(average_precision_score(y, dbo5)), 4),
            "auc": round(float(roc_auc_score(y, dbo5)), 4),
            "ap_ci": training._bootstrap(y, dbo5, average_precision_score),
            "auc_ci": training._bootstrap(y, dbo5, roc_auc_score),
        }

        tr_y = train.y.reset_index(drop=True)
        tr_g = train.groups.reset_index(drop=True)
        rate = tr_y.groupby(tr_g).mean()
        te_g = test.groups.reset_index(drop=True)
        clim = te_g.map(rate).fillna(0.0).to_numpy()
        clim_payload = {
            "ap": round(float(average_precision_score(y, clim)), 4),
            "auc": round(float(roc_auc_score(y, clim)), 4),
            "ap_ci": training._bootstrap(y, clim, average_precision_score),
            "auc_ci": training._bootstrap(y, clim, roc_auc_score),
        }

        payload = {
            "Persistencia (línea base)": pers,
            "Climatología por estación": clim_payload,
            "test_n": int(len(y)),
            "test_positives": int(y.sum()),
        }
        target = out / f"baselines_{key}.json"
        target.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
        print(f"{key}: n={len(y)} pos={int(y.sum())} · {target}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", default=".")
    args = parser.parse_args()
    main(args.out_dir)
