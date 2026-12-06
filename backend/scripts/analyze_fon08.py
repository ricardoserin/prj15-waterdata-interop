#!/usr/bin/env python
"""Analiza los resultados del experimento FON-08 (manual vs plataforma).

Lee un CSV con columnas: grupo, tiempo_min, errores, completitud, fidelidad.
Reporta t de Welch, d de Cohen e IC 95% de la diferencia de tiempo; compara
también errores, completitud y fidelidad (Mann-Whitney).

Uso (dentro del contenedor):  PYTHONPATH=/app python scripts/analyze_fon08.py resultados_FON08.csv
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats


def cohens_d(a, b):
    na, nb = len(a), len(b)
    sp = np.sqrt(((na - 1) * a.var(ddof=1) + (nb - 1) * b.var(ddof=1)) / (na + nb - 2))
    return float((a.mean() - b.mean()) / sp)


def welch(a, b):
    t, p = stats.ttest_ind(a, b, equal_var=False)
    return float(t), float(p)


def report(df: pd.DataFrame) -> None:
    man = df[df["grupo"].str.lower() == "manual"]
    pla = df[df["grupo"].str.lower().str.startswith("plat")]
    if man.empty or pla.empty:
        print("Faltan datos de uno de los grupos (manual/plataforma).")
        return

    print(f"n manual = {len(man)} · n plataforma = {len(pla)}")
    print()

    for col, name in (("tiempo_min", "Tiempo (min)"), ("errores", "Errores"),
                      ("completitud", "Completitud"), ("fidelidad", "Fidelidad")):
        a, b = man[col].to_numpy(float), pla[col].to_numpy(float)
        if col in ("tiempo_min", "errores"):
            stat, p = stats.mannwhitneyu(a, b, alternative="two-sided")
            d = cohens_d(a, b)
            print(f"{name}: manual mediana {np.median(a):.1f} · plataforma mediana {np.median(b):.1f}")
            print(f"  Mann-Whitney U p = {p:.4f} · d de Cohen = {d:.2f}")
        else:
            stat, p = stats.mannwhitneyu(a, b, alternative="two-sided")
            print(f"{name}: manual mediana {np.median(a):.3f} · plataforma mediana {np.median(b):.3f} · p = {p:.4f}")
        print()

    a = man["tiempo_min"].to_numpy(float)
    b = pla["tiempo_min"].to_numpy(float)
    t, p = welch(a, b)
    d = cohens_d(a, b)
    diff = a.mean() - b.mean()
    se = np.sqrt(a.var(ddof=1) / len(a) + b.var(ddof=1) / len(b))
    lo, hi = diff - 1.96 * se, diff + 1.96 * se
    reduccion = diff / a.mean() * 100
    print(f"Diferencia de tiempo: {diff:.1f} min (IC 95% {lo:.1f} a {hi:.1f})")
    print(f"Reducción de tiempo: {reduccion:.0f} %")
    print(f"t de Welch = {t:.2f} · p = {p:.4f} · d de Cohen = {d:.2f}")
    print()
    if p < 0.05 and d > 0.8:
        print("Conclusión: reducción estadísticamente significativa y de efecto grande.")
    elif p < 0.05:
        print("Conclusión: reducción estadísticamente significativa (efecto moderado/pequeño).")
    else:
        print("Conclusión: no se observó una reducción estadísticamente significativa.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("csv", type=Path)
    args = parser.parse_args()
    df = pd.read_csv(args.csv)
    report(df)
