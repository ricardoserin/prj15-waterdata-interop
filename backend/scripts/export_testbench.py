# -*- coding: utf-8 -*-
"""Exporta el banco de pruebas con fallas a tres CSVs (insumo del experimento FON-08).

Genera el mismo conjunto sintético y las mismas 812 fallas que testbench_ingest.py
(semillas 20251031 y 20251117), pero en lugar de verificar la ingesta, escribe los
archivos crudos en tres formatos institucionales para que los operadores los integren.

Salida: scripts/data/fon08_input/{formato_A.csv, formato_B.csv, formato_C.csv}
Columnas: estacion,fecha,variable,valor,unidad
"""
from __future__ import annotations

import random
from pathlib import Path

import pandas as pd

from app.seed.synthetic import generate

SEED_TEST = 20251117
OUT = Path(__file__).parent / "data" / "fon08_input"
OUT.mkdir(parents=True, exist_ok=True)

CANONICAL = {"PH": "unidad de pH", "OD": "mg/L", "CE": "µS/cm", "DBO5": "mg/L",
             "AS": "mg/L", "PB": "mg/L", "CD": "mg/L", "CTT": "NMP/100 mL",
             "TURB": "UNT", "TEMP_AGUA": "°C", "PRECIP": "mm", "TEMP_AIRE": "°C"}
METALS = {"AS", "PB", "CD"}


def es_number(x: float) -> str:
    s = repr(float(x))
    if "e" in s.lower():
        s = f"{x:.10f}".rstrip("0").rstrip(".")
    neg = s.startswith("-")
    if neg:
        s = s[1:]
    intpart, _, fracpart = s.partition(".")
    groups = []
    while len(intpart) > 3:
        groups.append(intpart[-3:])
        intpart = intpart[:-3]
    groups.append(intpart)
    intpart = ".".join(reversed(groups))
    out = intpart + (("," + fracpart) if (fracpart and fracpart.rstrip("0")) else "")
    return ("-" if neg else "") + out


def export_format(var, value, y, m, d, fmt):
    if fmt == "A":
        return f"{y:04d}-{m:02d}-{d:02d}", repr(float(value)), CANONICAL[var]
    if fmt == "B":
        date = f"{d:02d}/{m:02d}/{y:04d}"
        if var in METALS:
            unit, num = "µg/L", value * 1000.0
        elif var == "CE":
            unit, num = "mS/cm", value / 1000.0
        elif var == "TURB":
            unit, num = "NTU", value
        else:
            unit, num = CANONICAL[var], value
        return date, es_number(num), unit
    return f"{d:02d}/{m:02d}/{y:04d} 10:00", repr(float(value)), CANONICAL[var]


def main() -> None:
    df = generate(20251031).observations
    rng = random.Random(SEED_TEST)
    rows = []
    for rec in df.to_dict("records"):
        t = rec["observed_at"]
        rows.append({"station": rec["station_code"], "var": rec["variable_code"],
                     "truth_value": rec["value"], "year": t.year, "month": t.month,
                     "day": rng.randint(1, 28), "fmt": rng.choice(["A", "B", "C"])})
    n = len(rows)

    ph_idx = [i for i, r in enumerate(rows) if r["var"] == "PH"]
    metal_idx = [i for i, r in enumerate(rows) if r["var"] in METALS]
    ph_set, metal_set = set(ph_idx), set(metal_idx)
    pool = [i for i in range(n) if i not in ph_set and i not in metal_set]
    rng.shuffle(pool)
    faults = {}
    for c in ("estacion", "fecha", "no_numerico", "vacio", "unidad", "duplicado"):
        for idx in pool[:125]:
            faults[idx] = c
        del pool[:125]
    for idx in ph_idx[:31]:
        faults[idx] = "ph_fuera"
    for idx in metal_idx[:31]:
        faults[idx] = "metal_sin_unidad"

    out_rows = {"A": [], "B": [], "C": []}
    last_valid = None
    for idx, r in enumerate(rows):
        fault = faults.get(idx)
        if fault == "estacion":
            r["station"] = "SYN-XX-NOEXISTE"
        elif fault == "duplicado" and last_valid is not None:
            for k in ("station", "var", "year", "month", "day", "fmt", "truth_value"):
                r[k] = last_valid[k]

        var, y, m, d, fmt = r["var"], r["year"], r["month"], r["day"], r["fmt"]
        date_str, value_str, unit = export_format(var, r["truth_value"], y, m, d, fmt)

        if fault == "fecha":
            date_str = "31/02/2020" if fmt in ("B", "C") else "2020-02-31"
        elif fault == "no_numerico":
            value_str = "<LD"
        elif fault == "vacio":
            value_str = ""
        elif fault == "unidad":
            unit = "mg/ms"
        elif fault == "ph_fuera":
            value_str = "15,2" if fmt == "B" else "15.2"
        elif fault == "metal_sin_unidad":
            unit = None

        if fault != "duplicado":
            last_valid = dict(r)
        out_rows[fmt].append((r["station"], date_str, var, value_str, unit))

    for fmt in ("A", "B", "C"):
        frame = pd.DataFrame(out_rows[fmt], columns=["estacion", "fecha", "variable", "valor", "unidad"])
        frame.to_csv(OUT / f"formato_{fmt}.csv", index=False)
        print(f"formato_{fmt}.csv: {len(frame)} filas")

    print("exportado a:", OUT)


if __name__ == "__main__":
    main()
