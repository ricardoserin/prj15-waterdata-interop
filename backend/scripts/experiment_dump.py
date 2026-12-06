#!/usr/bin/env python
"""Vuelca las métricas y los IC (bootstrap) de TODOS los modelos de la partición principal.

Necesario para completar la Tabla 7 (IC de SVM, MLP, Híbrido A y Híbrido B).
Ejecuta el experimento canónico (`training.run`) y guarda experiment_syn.json y
experiment_gem.json con, para cada modelo: AP, AUC, exactitud balanceada, F1,
sensibilidad, especificidad y los IC de AP y AUC.

Uso (dentro del contenedor):  PYTHONPATH=/app python scripts/experiment_dump.py [--out-dir .]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.db.session import SessionLocal
from app.ml import training
from app.ml.dataset import build

SEED = 20251107


def main(out_dir: str = ".") -> None:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    with SessionLocal() as db:
        syn = build(db, origin="synthetic")
        gem = build(db, source="GEMSTAT", threshold=5.0)

    for key, ds in (("syn", syn), ("gem", gem)):
        result = training.run(ds, seed=SEED)
        payload = {
            name: res["metrics"]
            for name, res in result["models"].items()
        }
        payload["best_model"] = result["best_model"]
        payload["ranking"] = result["ranking"]
        target = out / f"experiment_{key}.json"
        target.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
        print(f"{key}: {len(payload) - 2} modelos · best={result['best_model']} · {target}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", default=".")
    args = parser.parse_args()
    main(args.out_dir)
