# -*- coding: utf-8 -*-
"""Re-ejecución de origen móvil y CV espacial sobre el esquema limpio verify_fon.

Importa los scripts del repositorio (rolling_origin.py, spatial_cv.py), parchea n_jobs=1
(el sandbox bloquea pipes de multiprocessing; los ajustes son deterministas) y ejecuta
main() de ambos con salida en _extras/recheck.
"""
from __future__ import annotations

import io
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

import rolling_origin  # noqa: E402
import spatial_cv  # noqa: E402
from app.ml import training  # noqa: E402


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
    sys.argv = ["rolling_origin.py", "--out-dir", r"str(Path(__file__).resolve().parent / "outputs")"]
    rolling_origin.main()
    sys.argv = ["spatial_cv.py", "--out-dir", r"str(Path(__file__).resolve().parent / "outputs")"]
    spatial_cv.main()
    print("ROBUST+SPATIAL LISTO")


if __name__ == "__main__":
    main()
