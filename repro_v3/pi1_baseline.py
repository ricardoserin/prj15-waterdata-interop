# -*- coding: utf-8 -*-
"""PI1 — línea base de integración: «analista con pandas» sin convenciones por fuente.
Compara con la plataforma (inicial 86.1% y corregida 100%) usando el mismo banco sintético.
Salida: _extras/recheck/pi1_baseline_v1.json"""
import io
import json
import random
import sys
import time

sys.path.insert(0, r"D:\Dev\prj15-interop-ambiental\_extras\pylibs")
sys.path.insert(0, r"D:\Dev\prj15-interop-ambiental\backend")
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

import pandas as pd

from app.seed.synthetic import generate

SEED_TEST = 20251117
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


def naive_date(date_str):
    """Analista: pd.to_datetime con dayfirst=False (predeterminado), sin zona horaria."""
    try:
        return pd.to_datetime(date_str, dayfirst=False, errors="raise")
    except Exception:
        try:
            return pd.to_datetime(date_str, dayfirst=False, format="mixed", errors="coerce")
        except Exception:
            return pd.NaT


def naive_number(value_str):
    """Analista: pd.to_numeric directo (el separador hispano «56.000» se lee como 56.0)."""
    try:
        return pd.to_numeric(value_str, errors="coerce")
    except Exception:
        return None


def main():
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

    t0 = time.perf_counter()
    valid_rows = value_ok = date_ok = time_ok = 0
    duplicates_kept = 0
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

        # analista: sin reglas de rechazo por estación (asume que existe), fecha con dayfirst=False,
        # número directo, unidad ignorada, duplicados conservados
        moment = naive_date(date_str.split(" ")[0] if fmt == "C" else date_str)
        if moment is pd.NaT or moment is None:
            continue  # fila ilegible
        number = naive_number(value_str)
        if number is None or pd.isna(number):
            continue
        # el analista NO aplica convenciones por fuente: usa el número tal cual
        # (los metales en µg/L del formato B se tratan como mg/L y la CE en mS/cm como µS/cm)
        value = number
        # el analista NO valida rangos ni rechaza estaciones
        if fault == "duplicado":
            duplicates_kept += 1
        valid_rows += 1
        last_valid = dict(r)
        if abs(value - r["truth_value"]) <= 1e-6 * max(1.0, abs(r["truth_value"])):
            value_ok += 1
        if moment.year == y and moment.month == m and moment.day == d:
            date_ok += 1
        if fmt == "C":
            if moment.hour == 15:
                time_ok += 1
        else:
            time_ok += 1
    dt = time.perf_counter() - t0
    canonical = n
    joint_ok = 0
    # recálculo conjunto: valor y fecha correctos sobre el universo canónico
    # (se reconstruye el bucle con los mismos rng para contabilizar filas)
    rng2 = random.Random(SEED_TEST)
    rows2 = []
    for rec in df.to_dict("records"):
        t = rec["observed_at"]
        rows2.append({"station": rec["station_code"], "var": rec["variable_code"],
                      "truth_value": rec["value"], "year": t.year, "month": t.month,
                      "day": rng2.randint(1, 28), "fmt": rng2.choice(["A", "B", "C"])})
    ph2 = [i for i, r in enumerate(rows2) if r["var"] == "PH"]
    me2 = [i for i, r in enumerate(rows2) if r["var"] in METALS]
    pool2 = [i for i in range(n) if i not in set(ph2) and i not in set(me2)]
    rng2.shuffle(pool2)
    faults2 = {}
    for c in ("estacion", "fecha", "no_numerico", "vacio", "unidad", "duplicado"):
        for idx in pool2[:125]:
            faults2[idx] = c
        del pool2[:125]
    for idx in ph2[:31]:
        faults2[idx] = "ph_fuera"
    for idx in me2[:31]:
        faults2[idx] = "metal_sin_unidad"
    last2 = None
    for idx, r in enumerate(rows2):
        fault = faults2.get(idx)
        if fault == "estacion":
            continue
        if fault == "duplicado" and last2 is not None:
            for k in ("station", "var", "year", "month", "day", "fmt", "truth_value"):
                r[k] = last2[k]
        var, y, m, d, fmt = r["var"], r["year"], r["month"], r["day"], r["fmt"]
        date_str, value_str, unit = export_format(var, r["truth_value"], y, m, d, fmt)
        if fault == "fecha":
            date_str = "31/02/2020" if fmt in ("B", "C") else "2020-02-31"
        elif fault == "no_numerico":
            value_str = "<LD"
        elif fault == "vacio":
            value_str = ""
        elif fault == "ph_fuera":
            value_str = "15,2" if fmt == "B" else "15.2"
        elif fault == "metal_sin_unidad":
            value_str = value_str
        moment = naive_date(date_str.split(" ")[0] if fmt == "C" else date_str)
        if moment is pd.NaT or moment is None:
            continue
        number = naive_number(value_str)
        if number is None or pd.isna(number):
            continue
        last2 = dict(r)
        v_ok = abs(number - r["truth_value"]) <= 1e-6 * max(1.0, abs(r["truth_value"]))
        d_ok = moment.year == y and moment.month == m and moment.day == d
        if v_ok and d_ok:
            joint_ok += 1
    out = {
        "pipeline": "analista con pandas (sin convenciones por fuente, sin linaje)",
        "filas_aceptadas": valid_rows,
        "filas_perdidas": canonical - valid_rows,
        "valor_correcto": round(100.0 * value_ok / max(1, valid_rows), 2),
        "fecha_correcta": round(100.0 * date_ok / max(1, valid_rows), 2),
        "hora_utc_correcta": round(100.0 * time_ok / max(1, valid_rows), 2),
        "valor_y_fecha_correctos_universo_canonico": round(100.0 * joint_ok / canonical, 2),
        "duplicados_conservados": duplicates_kept,
        "tiempo_segundos": round(dt, 3),
        "linaje": "ninguno",
        "plataforma_inicial": 86.1,
        "plataforma_corregida": 100.0,
    }
    with open(r"D:\Dev\prj15-interop-ambiental\_extras\recheck\pi1_baseline_v1.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
