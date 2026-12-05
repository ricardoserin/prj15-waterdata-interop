"""Interpretaciones contextuales para tablas y figuras.

Regla del proyecto: toda tabla o figura lleva al pie un texto con resumen, hallazgos, significado y
limitaciones, calculado a partir de los mismos datos que se grafican. Se describen asociaciones y
patrones; nunca se afirma causalidad. El mismo texto se reutiliza en exportaciones (H5).
"""

import math
from datetime import datetime

from app.schemas.common import Interpretation

SYNTHETIC_WARNING = (
    "Incluye datos SINTÉTICOS generados para demostración: describen el comportamiento del sistema, "
    "no el estado real del ambiente, y no constituyen evidencia científica."
)
ECA_SCOPE = (
    "Los umbrales ECA usados corresponden a DS N.° 004-2017-MINAM, Categoría 3 D1 (riego de vegetales); no aplican a otros usos del agua."
)


def fmt(x: float | None, nd: int = 2) -> str:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "s/d"
    return f"{x:,.{nd}f}"  # convención es-PE (CLDR): coma de miles y punto decimal, igual que la interfaz


def fmt_auto(x: float | None) -> str:
    """Decimales según magnitud: 0 para ≥100, 2 para ≥1 y 4 para valores menores."""
    if x is None:
        return "s/d"
    a = abs(x)
    return fmt(x, 0 if a >= 100 else 2 if a >= 1 else 4)


def pct(x: float | None, nd: int = 1) -> str:
    return "s/d" if x is None else f"{fmt(100 * x, nd)} %"


def wilson_ci(k: int, n: int, z: float = 1.959964) -> tuple[float, float]:
    if n == 0:
        return (math.nan, math.nan)
    p = k / n
    den = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return (max(0.0, centre - half), min(1.0, centre + half))


def _period(a: datetime | None, b: datetime | None) -> str:
    if not a or not b:
        return "sin periodo definido"
    return f"{a:%m/%Y} a {b:%m/%Y}"


def summary(k: dict, synthetic_share: float) -> Interpretation:
    hall = [
        f"La completitud media de metadatos de las fuentes es {pct(k['metadata_completeness'])}; "
        f"{k['sources_verified']} de {k['sources']} fuentes tienen el acceso verificado.",
        f"Cobertura de linaje: {pct(k['lineage_coverage'])} de las observaciones referencian una versión de dataset.",
    ]
    if k.get("exceedance_rate") is not None:
        lo, hi = k["exceedance_ci"]
        hall.append(f"{pct(k['exceedance_rate'])} de las observaciones con umbral ECA lo exceden (IC 95 % Wilson: {pct(lo)}–{pct(hi)}).")
    lim = ["Los conteos miden volumen integrado, no calidad del dato; la calidad se evalúa en el módulo M05 (H2)."]
    if synthetic_share > 0:
        lim.insert(0, SYNTHETIC_WARNING)
    lim.append(ECA_SCOPE)
    return Interpretation(
        resumen=(
            f"Se integran {fmt(k['observations'], 0)} observaciones de {k['stations']} estaciones y "
            f"{k['variables']} variables, procedentes de {k['sources']} fuentes, en el periodo "
            f"{_period(k['period_start'], k['period_end'])}."
        ),
        hallazgos=hall,
        significado=(
            "Estos indicadores describen el alcance y la trazabilidad de la infraestructura. Una completitud de metadatos "
            "y una cobertura de linaje altas son condición para reproducir análisis; no indican por sí solas mejor calidad ambiental."
        ),
        limitaciones=lim,
    )


def timeseries(var: dict, points: list[dict], trend: dict | None, seasonal: dict | None, synthetic: bool) -> Interpretation:
    if not points:
        return Interpretation(
            resumen=f"No hay observaciones de {var['name']} para los filtros seleccionados.",
            significado="Sin datos no es posible describir la evolución temporal.",
            limitaciones=["Revise el periodo, la estación o el origen de datos seleccionados."],
        )
    means = [p["mean"] for p in points if p["mean"] is not None]
    unit = var["canonical_unit"]
    hall = [f"Media mensual entre {fmt_auto(min(means))} y {fmt_auto(max(means))} {unit} a lo largo de {len(points)} meses con datos."]
    if var.get("eca_min") is not None or var.get("eca_max") is not None:
        months_out = sum(1 for p in points if p.get("exceeds"))
        hall.append(f"En {months_out} de {len(points)} meses la media mensual queda fuera del rango ECA.")
    if trend:
        if trend["p_value"] < 0.05:
            direction = "creciente" if trend["tau"] > 0 else "decreciente"
            hall.append(
                f"Tendencia monótona {direction} (Kendall τ = {fmt(trend['tau'], 3)}, p = {fmt(trend['p_value'], 4)}; "
                f"pendiente de Theil-Sen ≈ {fmt_auto(trend['slope_per_year'])} {unit}/año)."
            )
        else:
            hall.append(
                f"No se detecta tendencia monótona significativa (Kendall τ = {fmt(trend['tau'], 3)}, p = {fmt(trend['p_value'], 3)})."
            )
    if seasonal:
        hall.append(f"Los valores medios más altos se observan en {seasonal['max_month']} y los más bajos en {seasonal['min_month']}.")
    lim = [
        "La media mensual agrega estaciones con distinta cantidad de muestras; meses con pocas muestras son menos fiables (ver n por punto).",
        "La prueba de Kendall asume independencia; la autocorrelación y la estacionalidad pueden sobrestimar la significancia.",
        "Una tendencia o estacionalidad es una asociación con el tiempo, no identifica causas.",
    ]
    if synthetic:
        lim.insert(0, SYNTHETIC_WARNING)
    if var.get("eca_reference"):
        lim.append(ECA_SCOPE)
    return Interpretation(
        resumen=f"Evolución mensual de {var['name']} ({unit}) con banda mínimo–máximo y referencia ECA cuando existe.",
        hallazgos=hall,
        significado="Permite identificar periodos con valores atípicos o fuera de norma que conviene revisar en el control de calidad y en el análisis exploratorio.",
        limitaciones=lim,
    )


def exceedances(rows: list[dict], synthetic: bool) -> Interpretation:
    with_data = [r for r in rows if r["n"] > 0]
    if not with_data:
        return Interpretation(resumen="No hay observaciones con umbral ECA para los filtros.", significado="Sin datos.", limitaciones=[])
    top = max(with_data, key=lambda r: r["rate"])
    low = min(with_data, key=lambda r: r["rate"])
    hall = [
        f"Mayor proporción de excedencia: {top['name']} con {pct(top['rate'])} (IC 95 % {pct(top['ci_low'])}–{pct(top['ci_high'])}, n = {top['n']}).",
        f"Menor proporción: {low['name']} con {pct(low['rate'])} (n = {low['n']}).",
    ]
    overlapping = [r["name"] for r in with_data if r is not top and r["ci_high"] >= top["ci_low"]]
    if overlapping:
        hall.append(
            "Los intervalos de "
            + ", ".join(overlapping)
            + f" se solapan con el de {top['name']}; la diferencia puede no ser significativa."
        )
    lim = [
        "Proporciones calculadas sobre observaciones individuales; estaciones con más muestreos pesan más.",
        "Exceder un ECA indica incumplimiento de un estándar de calidad, no identifica la fuente de la contaminación.",
        ECA_SCOPE,
    ]
    if synthetic:
        lim.insert(0, SYNTHETIC_WARNING)
    return Interpretation(
        resumen=f"Proporción de observaciones que exceden el ECA para {len(with_data)} parámetros regulados.",
        hallazgos=hall,
        significado="Orienta la priorización de parámetros para vigilancia y para la tarea de predicción de excedencias (H4).",
        limitaciones=lim,
    )


def station_map(var: dict, stations: list[dict], synthetic: bool) -> Interpretation:
    with_data = [s for s in stations if s["n"] > 0]
    hall = []
    rated = [s for s in with_data if s.get("exceedance_rate") is not None]
    if rated:
        worst = max(rated, key=lambda s: s["exceedance_rate"])
        hall.append(
            f"La estación con mayor proporción de excedencias de {var['name']} es {worst['name']} ({pct(worst['exceedance_rate'])}, n = {worst['n']})."
        )
        basins: dict[str, list[float]] = {}
        for s in rated:
            basins.setdefault(s.get("basin") or "sin cuenca", []).append(s["exceedance_rate"])
        if len(basins) > 1:
            b_worst = max(basins, key=lambda b: sum(basins[b]) / len(basins[b]))
            hall.append(f"Por cuenca, la proporción media más alta corresponde a {b_worst}.")
    missing = len(stations) - len(with_data)
    if missing:
        hall.append(f"{missing} estaciones no tienen datos de {var['name']} en el periodo.")
    lim = [
        "La ubicación muestra dónde se mide, no la extensión espacial del fenómeno; no se interpola entre estaciones.",
        "Proporciones con n pequeño son inestables.",
    ]
    if synthetic:
        lim.insert(0, SYNTHETIC_WARNING + " Las coordenadas sintéticas son aproximadas y no corresponden a estaciones oficiales.")
    return Interpretation(
        resumen=f"Distribución espacial de {len(stations)} estaciones; el color indica la proporción de mediciones de {var['name']} que exceden el ECA.",
        hallazgos=hall or ["Sin datos suficientes para comparar estaciones."],
        significado="Ayuda a localizar estaciones y cuencas que requieren revisión prioritaria.",
        limitaciones=lim,
    )
