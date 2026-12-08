# -*- coding: utf-8 -*-
"""Regenera la Figura 5 con el origen móvil GEMStat de 6 años (incluye 2023)."""
import io
import json
import os
import sys

sys.path.insert(0, r"D:\Dev\prj15-interop-ambiental\_extras\pylibs")
sys.path.insert(1, r"C:\Users\serin\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\Lib\site-packages")
os.environ["MPLCONFIGDIR"] = r"D:\Dev\prj15-interop-ambiental\_extras\mplcache"
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

R = r"str(Path(__file__).resolve().parent / "outputs")"

MODELS = [
    ("Regresión logística", "#1f77b4", "-"),
    ("Random Forest", "#ff7f0e", "-"),
    ("XGBoost", "#2ca02c", "-"),
    ("LightGBM", "#d62728", "-"),
    ("SVM", "#9467bd", "-"),
    ("MLP", "#8c564b", "-"),
    ("Híbrido A · soft voting", "#17becf", "-"),
    ("Híbrido B · stacking", "#bcbd22", "-"),
]
BASE = [
    ("Persistencia", "#000000", "--"),
    ("Persistencia media móvil 3 meses", "#555555", ":"),
    ("Climatología por estación", "#999999", "-."),
]
TITLE = {"syn": "Sintético (prueba 2024–2025, n = 233; 28 positivos)",
         "gem": "GEMStat Croacia (prueba 2021–2023, n = 1,633; 149 positivos)"}
YEARS = {"syn": [2020, 2021, 2022, 2023, 2024, 2025],
         "gem": [2017, 2018, 2019, 2021, 2022, 2023]}
ROLL_COLS = {"syn": ("Persistencia", "LR", "RF", "XGB", "Voting"),
             "gem": ("Persistencia", "LR", "RF", "XGB", "Voting")}
ROLL_LABEL = {"Persistencia": "Persistencia", "LR": "Regresión logística", "RF": "Bosque aleatorio",
              "XGB": "XGBoost", "Voting": "Votación suave"}
ROLL_COLOR = {"Persistencia": "#000000", "LR": "#1f77b4", "RF": "#ff7f0e",
              "XGB": "#2ca02c", "Voting": "#17becf"}


def load(name):
    with open(os.path.join(R, name), encoding="utf-8") as f:
        return json.load(f)


def main():
    mains = {k: load(f"main_v3_{k}.json") for k in ("syn", "gem")}
    curves = load("baselines_curves.json")
    robs = {"syn": load(os.path.join(R, "robust_v3_syn.json")),
            "gem": load(os.path.join(R, "robust_v3_gem.json"))}

    plt.rcParams.update({"font.size": 8, "axes.titlesize": 9, "font.family": "DejaVu Sans"})
    fig, axes = plt.subplots(2, 2, figsize=(9, 6.8))

    for col, key in enumerate(("syn", "gem")):
        ax = axes[0, col]
        m = mains[key]
        prev = float(m["split"]["test_positives"]) / m["split"]["test_rows"]
        ax.axhline(prev, color="#777777", lw=1, ls="--", zorder=0)
        for name, color, ls in BASE:
            keyb = "ma3" if "media" in name else ("persistence" if "Persistencia" == name else "climatology")
            rec, prec = curves[key][keyb]
            ax.plot(rec, prec, color=color, ls=ls, lw=1.4, label=name)
        for name, color, ls in MODELS:
            prc = m["models"][name]["pr_curve"]
            rec = [p[0] for p in prc]
            prec = [p[1] for p in prc]
            ax.plot(rec, prec, color=color, ls=ls, lw=1.2, label=name)
        ax.set_xlabel("Sensibilidad (recall)")
        ax.set_ylabel("Precisión")
        ax.set_title(("A " if col == 0 else "B ") + TITLE[key])
        ax.set_xlim(0, 1)
        ax.set_ylim(0, 1)
        ax.grid(alpha=0.3)
        if col == 0:
            ax.legend(fontsize=6.5, loc="upper right", framealpha=0.9)

    for col, key in enumerate(("syn", "gem")):
        ax = axes[1, col]
        rows = robs[key]["rolling"]
        years = [r["year"] for r in rows]
        for c in ROLL_COLS[key]:
            vals = [r[c] for r in rows]
            ax.plot(years, vals, marker="o", ms=3.5, lw=1.2, color=ROLL_COLOR[c], label=ROLL_LABEL[c])
        for r in rows:
            ax.annotate(str(r["pos"]), (r["year"], 1.02), ha="center", va="bottom",
                        fontsize=6.5, color="#555555", xycoords=("data", "axes fraction"))
        ax.set_xlabel("Año")
        ax.set_ylabel("Precisión promedio")
        ax.set_ylim(0, 1.12)
        ax.set_title(("C " if col == 0 else "D ") + ("Sintético" if key == "syn" else "GEMStat Croacia") + " — origen móvil")
        ax.grid(alpha=0.3)
        ax.set_xticks(years)
        if col == 0:
            ax.legend(fontsize=6.5, loc="lower left", framealpha=0.9)

    fig.tight_layout()
    target = os.path.join(R, "Figura5_v3.png")
    fig.savefig(target, dpi=200)
    print("guardado:", target)


if __name__ == "__main__":
    main()
