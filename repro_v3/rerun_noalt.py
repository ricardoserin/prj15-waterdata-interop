# -*- coding: utf-8 -*-
"""CV espacial SIN el predictor de altitud (ablación declarada en Métodos §2.9 iii)."""
from __future__ import annotations

import io
import json
import os
import sys

os.environ["DATABASE_URL"] = (
    "postgresql+psycopg://interop:cambie-esta-clave@localhost:5432/interop"
    "?options=-csearch_path%3Dverify_fon%2Cpublic"
)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

import optuna  # noqa: E402

optuna.logging.set_verbosity(optuna.logging.WARNING)

sys.path.insert(0, r"D:\Dev\prj15-interop-ambiental\backend\scripts")
import spatial_cv  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.ml import training  # noqa: E402
from app.ml.dataset import build  # noqa: E402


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


def main():
    patch()
    with SessionLocal() as db:
        syn = build(db, origin="synthetic")
        gem = build(db, source="GEMSTAT", threshold=5.0)
    out = {}
    for key, ds in (("syn", syn), ("gem", gem)):
        ds.X = ds.X.drop(columns=["altitude_m"])
        payload = spatial_cv.spatial_cv(ds)
        out[key] = payload
        print(f"{key} sin altitud: {payload['summary']}")
    target = r"str(Path(__file__).resolve().parent / "outputs")\spatial_noalt.json"
    with open(target, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print("NOALT LISTO")


if __name__ == "__main__":
    main()
