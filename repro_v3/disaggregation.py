# -*- coding: utf-8 -*-
"""R19b — Desagregación por horizonte (1 vs 2 meses) y por vertiente croata + calibración isotónica.
Salida: _extras/recheck/disaggregation_v3.json"""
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
from sklearn.metrics import average_precision_score, brier_score_loss
from sklearn.isotonic import IsotonicRegression
from sklearn.model_selection import TimeSeriesSplit

from app.db.session import SessionLocal
from app.ml import training
from app.ml.dataset import build

R = r"D:\Dev\prj15-interop-ambiental\_extras\recheck"


def ap_by_group(y, p, mask):
    if mask.sum() == 0 or len(np.unique(y[mask])) < 2:
        return None, int(mask.sum()), int(y[mask].sum())
    return round(float(average_precision_score(y[mask], p[mask])), 4), int(mask.sum()), int(y[mask].sum())


def main():
    out = {}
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
        yte = ds.y[~train].reset_index(drop=True)
        tgt_te = np.asarray(ds.target_dates[~train].reset_index(drop=True))
        dte = np.asarray(ds.dates[~train].reset_index(drop=True))
        ratio = float((ytr == 0).sum() / max((ytr == 1).sum(), 1))
        model = training._xgb(params, ratio).fit(Xtr, ytr)
        p = model.predict_proba(Xte)[:, 1]

        horizon = (pd.DatetimeIndex(pd.to_datetime(tgt_te)).to_period("M").astype("int64") -
                   pd.DatetimeIndex(pd.to_datetime(dte)).to_period("M").astype("int64"))
        h1 = np.asarray(horizon) == 1
        h2 = np.asarray(horizon) == 2
        ap1, n1, pos1 = ap_by_group(np.asarray(yte), p, h1)
        ap2, n2, pos2 = ap_by_group(np.asarray(yte), p, h2)
        res = {"horizon_1m": {"ap": ap1, "n": n1, "pos": pos1},
               "horizon_2m": {"ap": ap2, "n": n2, "pos": pos2}}

        # vertiente croata (solo GEM)
        if key == "gem":
            from app.models.catalog import Station, Source
            with SessionLocal() as db:
                rows = db.query(Station).join(Source).filter(Source.code == "GEMSTAT").all()
                info = {s.code: (s.basin or "sin atributo") for s in rows}
            st = np.asarray(ds.groups[~train].reset_index(drop=True))
            basins = {}
            for s in np.unique(st):
                basins.setdefault(info.get(s, "sin atributo"), []).append(s)
            res["basins"] = {}
            for b, slist in basins.items():
                mask = np.isin(st, slist)
                apb, nb, posb = ap_by_group(np.asarray(yte), p, mask)
                res["basins"][str(b)] = {"ap": apb, "n": nb, "pos": posb}

        # calibración isotónica con probas fuera de pliegue (train)
        oof = np.zeros(len(ytr))
        tss = TimeSeriesSplit(n_splits=5)
        for tr, va in tss.split(Xtr):
            mf = training._xgb(params, ratio).fit(Xtr.iloc[tr], ytr.iloc[tr])
            oof[va] = mf.predict_proba(Xtr.iloc[va])[:, 1]
        iso = IsotonicRegression(out_of_bounds="clip").fit(oof, ytr)
        pcal = iso.predict(p)
        res["calibration"] = {
            "brier_raw": round(float(brier_score_loss(yte, p)), 4),
            "brier_isotonic": round(float(brier_score_loss(yte, pcal)), 4),
            "ap_raw": round(float(average_precision_score(yte, p)), 4),
            "ap_isotonic": round(float(average_precision_score(yte, pcal)), 4),
        }
        out[key] = res
        print(f"[{key}] h1={ap1} (n={n1}) h2={ap2} (n={n2}) | Brier {res['calibration']['brier_raw']} -> {res['calibration']['brier_isotonic']}", flush=True)
        if key == "gem":
            for b, v in res["basins"].items():
                print(f"   vertiente {b}: AP {v['ap']} n={v['n']} pos={v['pos']}", flush=True)
    with open(f"{R}\\disaggregation_v3.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print("guardado disaggregation_v3.json")


if __name__ == "__main__":
    main()
