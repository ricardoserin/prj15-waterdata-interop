#!/usr/bin/env python
"""Analiza los resultados del experimento FON-08 (manual vs plataforma).

Lee un CSV con columnas: grupo, tiempo_min, errores, completitud, fidelidad.
Reporta t de Welch, d de Cohen e IC 95% de la diferencia de tiempo, y compara
errores/completitud/fidelidad (Mann-Whitney U). Sin dependencias externas (numpy +
math); los p-valores usan la aproximación normal (válida para n >= 8 en total).

Uso:  python scripts/analyze_fon08.py resultados_FON08.csv
"""
from __future__ import annotations

import argparse
import math
from pathlib import Path

import numpy as np
import pandas as pd


def norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def welch(a: np.ndarray, b: np.ndarray):
    na, nb = len(a), len(b)
    va, vb = a.var(ddof=1), b.var(ddof=1)
    t = float((a.mean() - b.mean()) / math.sqrt(va / na + vb / nb))
    df = float((va / na + vb / nb) ** 2 / ((va / na) ** 2 / (na - 1) + (vb / nb) ** 2 / (nb - 1)))
    p = 2.0 * (1.0 - norm_cdf(abs(t)))
    return t, df, p


def cohens_d(a: np.ndarray, b: np.ndarray) -> float:
    na, nb = len(a), len(b)
    sp = math.sqrt(((na - 1) * a.var(ddof=1) + (nb - 1) * b.var(ddof=1)) / (na + nb - 2))
    return float((a.mean() - b.mean()) / sp)


def mann_whitney(a: np.ndarray, b: np.ndarray):
    na, nb = len(a), len(b)
    ranks = pd.Series(np.concatenate([a, b])).rank().to_numpy()
    U = float(ranks[:na].sum() - na * (na + 1) / 2)
    mean_U = na * nb / 2
    std_U = math.sqrt(na * nb * (na + nb + 1) / 12)
    z = (U - mean_U) / std_U
    p = 2.0 * (1.0 - norm_cdf(abs(z)))
    return U, p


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
        a = man[col].to_numpy(float)
        b = pla[col].to_numpy(float)
        _, p = mann_whitney(a, b)
        print(f"{name}: manual mediana {np.median(a):.2f} · plataforma mediana {np.median(b):.2f} · p = {p:.4f}")
    print()

    a = man["tiempo_min"].to_numpy(float)
    b = pla["tiempo_min"].to_numpy(float)
    t, _df, p = welch(a, b)
    d = cohens_d(a, b)
    diff = a.mean() - b.mean()
    se = math.sqrt(a.var(ddof=1) / len(a) + b.var(ddof=1) / len(b))
    lo, hi = diff - 1.96 * se, diff + 1.96 * se
    reduccion = diff / a.mean() * 100
    print(f"Diferencia de tiempo: {diff:.1f} min (IC 95% {lo:.1f} a {hi:.1f})")
    print(f"Reducción de tiempo: {reduccion:.0f} %")
    print(f"t de Welch = {t:.2f} · p = {p:.4f} · d de Cohen = {d:.2f}")
    print()
    if p < 0.05 and abs(d) > 0.8:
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
