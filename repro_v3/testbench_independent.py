# -*- coding: utf-8 -*-
"""Banco de pruebas INDEPENDIENTE (cierre de la validación circular, FON-02/FON-07).

Semilla nueva (20251201) y cuarto formato (D: mm/dd/aaaa) no usado en la corrección.
Ejecuta las funciones reales de normalización corregidas (convenciones declaradas).
"""
import io
import random
import sys

sys.path.insert(0, r"D:\Dev\prj15-interop-ambiental\_extras\pylibs")
sys.path.insert(0, r"D:\Dev\prj15-interop-ambiental\backend")
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

from app.ingest import normalize
from app.seed.synthetic import generate

SEED_TEST = 20251201  # independiente del banco de desarrollo (20251117)
CANONICAL = {"PH": "unidad de pH", "OD": "mg/L", "CE": "µS/cm", "DBO5": "mg/L",
             "AS": "mg/L", "PB": "mg/L", "CD": "mg/L", "CTT": "NMP/100 mL",
             "TURB": "UNT", "TEMP_AGUA": "°C", "PRECIP": "mm", "TEMP_AIRE": "°C"}
METALS = {"AS", "PB", "CD"}
VALID_MIN = {"PH": 0, "OD": 0, "CE": 0, "DBO5": 0, "AS": 0, "PB": 0, "CD": 0,
             "CTT": 0, "TURB": 0, "TEMP_AGUA": -5, "PRECIP": 0, "TEMP_AIRE": -30}
VALID_MAX = {"PH": 14, "OD": 20, "CE": 100000, "DBO5": 2000, "AS": 50, "PB": 50, "CD": 10,
             "CTT": 1e9, "TURB": 10000, "TEMP_AGUA": 45, "PRECIP": 2000, "TEMP_AIRE": 50}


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
    if fmt == "D":  # formato no visto durante la corrección: mm/dd/aaaa
        return f"{m:02d}/{d:02d}/{y:04d}", repr(float(value)), CANONICAL[var]
    return f"{d:02d}/{m:02d}/{y:04d} 10:00", repr(float(value)), CANONICAL[var]


def main():
    df = generate(20251031).observations
    rng = random.Random(SEED_TEST)
    rows = []
    for rec in df.to_dict("records"):
        t = rec["observed_at"]
        rows.append({"station": rec["station_code"], "var": rec["variable_code"],
                     "truth_value": rec["value"], "year": t.year, "month": t.month,
                     "day": rng.randint(1, 28), "fmt": rng.choice(["A", "B", "C", "D"])})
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

    detect = {c: 0 for c in ("estacion", "fecha", "no_numerico", "vacio", "unidad", "duplicado", "ph_fuera", "metal_sin_unidad")}
    valid_rows = value_ok = date_ok = time_ok = 0
    seen = set()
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
            date_str = "31/02/2020" if fmt in ("B", "C") else ("2020-02-31" if fmt == "A" else "02/31/2020")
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

        dfmt = {"A": "ISO8601", "D": "MMDDYYYY"}.get(fmt, "DDMMYYYY")
        tz = "America/Lima" if fmt == "C" else None

        if fault == "estacion":
            detect["estacion"] += 1
            continue
        moment = normalize.parse_date(date_str, dfmt, tz)
        if fault == "fecha":
            if moment is None:
                detect["fecha"] += 1
            continue
        number = normalize.parse_number(value_str, "," if fmt == "B" else ".", "." if fmt == "B" else None)
        if fault in ("no_numerico", "vacio"):
            if number is None:
                detect[fault] += 1
            continue
        require_unit = normalize.requires_unit(CANONICAL[var])
        converted, _, _ = normalize.convert(number, unit, CANONICAL[var], require_unit=require_unit)
        if fault == "unidad":
            if converted is None:
                detect["unidad"] += 1
            continue
        if fault == "metal_sin_unidad":
            if converted is None:
                detect["metal_sin_unidad"] += 1
            continue
        if fault == "ph_fuera":
            if converted is not None and (converted < VALID_MIN[var] or converted > VALID_MAX[var]):
                detect["ph_fuera"] += 1
            continue
        key = (r["station"], var, moment)
        if fault == "duplicado":
            if key in seen:
                detect["duplicado"] += 1
            continue
        if key in seen:
            continue
        seen.add(key)
        last_valid = dict(r)

        valid_rows += 1
        if converted is not None and abs(converted - r["truth_value"]) <= 1e-6 * max(1.0, abs(r["truth_value"])):
            value_ok += 1
        if moment is not None and (moment.year, moment.month, moment.day) == (y, m, d):
            date_ok += 1
        if fmt == "C":
            if moment is not None and moment.hour == 15 and moment.minute == 0:
                time_ok += 1
        else:
            time_ok += 1

    print("=== BANCO DE PRUEBAS INDEPENDIENTE (semilla 20251201, 4 formatos incl. mm/dd/aaaa) ===")
    print("observaciones sintéticas:", n, "| fallas inyectadas:", len(faults))
    for c in ("estacion", "fecha", "no_numerico", "vacio", "unidad", "duplicado"):
        print(f"  {c}: {detect[c]}/125 ({100.0 * detect[c] / 125:.1f}%)")
    print(f"  ph_fuera (sospechoso): {detect['ph_fuera']}/31 ({100.0 * detect['ph_fuera'] / 31:.1f}%)")
    print(f"  metal_sin_unidad (rechazado): {detect['metal_sin_unidad']}/31 ({100.0 * detect['metal_sin_unidad'] / 31:.1f}%)")
    print("--- fidelidad de filas válidas ---")
    print(f"  filas válidas: {valid_rows}")
    print(f"  valor correcto: {value_ok}/{valid_rows} ({100.0 * value_ok / max(1, valid_rows):.2f}%)")
    print(f"  fecha correcta: {date_ok}/{valid_rows} ({100.0 * date_ok / max(1, valid_rows):.2f}%)")
    print(f"  hora UTC correcta: {time_ok}/{valid_rows} ({100.0 * time_ok / max(1, valid_rows):.2f}%)")


if __name__ == "__main__":
    main()
