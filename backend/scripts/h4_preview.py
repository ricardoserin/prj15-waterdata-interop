"""Utilidad de línea de comandos: entrena el experimento H4 sin pasar por la API.

Uso: docker compose exec backend python scripts/h4_preview.py [AAAA-MM-DD]
"""

from __future__ import annotations

import json
import sys
import time
from datetime import datetime

from app.db.session import SessionLocal
from app.ml import dataset, training


def main() -> None:
    cutoff = datetime.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else datetime(2024, 1, 1)
    with SessionLocal() as db:
        frame = dataset.build(db)
    started = time.perf_counter()
    result = training.run(frame, cutoff)
    print(f"elapsed={time.perf_counter() - started:.1f}s reported={result['elapsed_seconds']}s")
    print(f"dataset rows={result['dataset']['n_rows']} train={result['dataset']['train_rows']} test={result['dataset']['test_rows']}")
    print(f"best={result['best_model']}")
    for name, payload in result["models"].items():
        m = payload["metrics"]
        print(
            f"{name:30s} AP={m['average_precision']:.3f} AUC={m['roc_auc']:.3f} "
            f"BAcc={m['balanced_accuracy']:.3f} F1={m['f1']:.3f} CM={m['confusion']}"
        )
    print("cv_ap=" + json.dumps({k: v["cv"]["mean"].get("average_precision") for k, v in result["models"].items()}))
    print("mcnemar=" + json.dumps(result["stats"]["mcnemar"]))
    print("bootstrap=" + json.dumps(result["stats"]["bootstrap_ap_difference"]))
    print("friedman=" + json.dumps(result["stats"]["friedman"]))
    print("shap=" + str(result["shap"].get("method")) + " " + str([f["feature"] for f in result["shap"].get("global", [])[:5]]))
    print("local_cases=" + str(len(result["shap"].get("local", []))))


if __name__ == "__main__":
    main()
