# -*- coding: utf-8 -*-
"""Curvas PR de líneas base y valores de origen móvil para regenerar la Fig. 5."""
from __future__ import annotations

import io
import json
import os
import sys
from datetime import datetime

os.environ["DATABASE_URL"] = (
    "postgresql+psycopg://interop:cambie-esta-clave@localhost:5432/interop"
    "?options=-csearch_path%3Dverify_fon%2Cpublic"
)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

import numpy as np
from sklearn.metrics import precision_recall_curve

from app.db.session import SessionLocal
from app.ml.dataset import build

OUT = r"str(Path(__file__).resolve().parent / "outputs")\baselines_curves.json"
CUT = {"syn": datetime(2024, 1, 1), "gem": datetime(2020, 1, 1)}


def downsample(x, y, max_points=120):
    x, y = np.asarray(x), np.asarray(y)
    if len(x) <= max_points:
        idx = np.arange(len(x))
    else:
        idx = np.unique(np.linspace(0, len(x) - 1, max_points).astype(int))
    return x[idx].round(4).tolist(), y[idx].round(4).tolist()


def pr(y, score):
    prec, rec, _ = precision_recall_curve(y, score)
    return downsample(rec[::-1], prec[::-1])


def main():
    out = {}
    with SessionLocal() as db:
        syn = build(db, origin="synthetic")
        gem = build(db, source="GEMSTAT", threshold=5.0)
    for key, ds, cut in (("syn", syn, CUT["syn"]), ("gem", gem, CUT["gem"])):
        test_mask = ds.dates >= cut
        y = np.asarray(ds.y[test_mask])
        g = np.asarray(ds.groups[test_mask])
        dbo5 = np.asarray(ds.X[test_mask]["DBO5"])
        roll3 = np.asarray(ds.X[test_mask]["roll3"]).copy()
        med = float(ds.X[~test_mask]["roll3"].median())
        roll3[np.isnan(roll3)] = med
        tr_y = ds.y[~test_mask].reset_index(drop=True)
        tr_g = ds.groups[~test_mask].reset_index(drop=True)
        rate = tr_y.groupby(tr_g).mean()
        gs = ds.groups[test_mask].reset_index(drop=True)
        clim = gs.map(rate).fillna(0.0).to_numpy()
        out[key] = {
            "n": int(len(y)),
            "positives": int(y.sum()),
            "persistence": pr(y, dbo5),
            "ma3": pr(y, roll3),
            "climatology": pr(y, clim),
        }
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print("OK:", {k: (v["n"], v["positives"]) for k, v in out.items()})


if __name__ == "__main__":
    main()
