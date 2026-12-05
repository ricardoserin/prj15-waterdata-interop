"""Contenido de los informes: KPIs, tablas y figuras con su interpretación.

Un mismo modelo de contenido alimenta PDF, DOCX y XLSX, de modo que las tres salidas cuentan lo mismo.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditEvent, MLExperiment, Source, Variable
from app.reports import figures
from app.services import catalog as catalog_svc
from app.services import dashboard as dash
from app.services import eda as eda_svc
from app.services import interpretation as interp
from app.services.audit import verify_chain

MODEL_ORDER = [
    "Regresión logística", "Random Forest", "XGBoost", "LightGBM", "SVM", "MLP",
    "Híbrido A · soft voting", "Híbrido B · stacking",
]
ACCESS = {"api": "API", "descarga": "Descarga", "portal": "Portal", "servicio_ogc": "Servicio OGC", "carga_manual": "Carga manual"}
VERIFY = {"pendiente": "Pendiente", "verificada": "Verificada", "sin_acceso": "Sin acceso"}
KINDS = {
    "operational": "Informe operacional",
    "management": "Informe gerencial",
    "scientific": "Informe científico",
    "audit": "Informe de auditoría",
}


@dataclass
class TableBlock:
    number: int
    title: str
    columns: list[dict]
    rows: list[dict]
    source: str
    interpretation: dict


@dataclass
class FigureBlock:
    number: int
    title: str
    png: bytes
    source: str
    interpretation: dict


@dataclass
class Report:
    kind: str
    title: str
    subtitle: str
    generated_at: datetime
    username: str
    filters: list[str]
    banner: str | None
    kpis: list[dict] = field(default_factory=list)
    tables: list[TableBlock] = field(default_factory=list)
    figures: list[FigureBlock] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def filename_base(self) -> str:
        return f"PRJ15_{self.kind}_{self.generated_at:%Y%m%d_%H%M}"


_SUBSCRIPTS = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")


def _sanitize(value):
    """Helvetica y Calibri no siempre tienen subíndices: se convierten a dígitos."""
    if isinstance(value, str):
        return value.translate(_SUBSCRIPTS)
    if isinstance(value, list):
        return [_sanitize(v) for v in value]
    if isinstance(value, dict):
        return {k: _sanitize(v) for k, v in value.items()}
    return value


def _sanitize_report(report: "Report") -> "Report":
    report.title = _sanitize(report.title)
    report.subtitle = _sanitize(report.subtitle)
    report.filters = _sanitize(report.filters)
    report.banner = _sanitize(report.banner)
    report.notes = _sanitize(report.notes)
    report.kpis = _sanitize(report.kpis)
    for table in report.tables:
        table.title = _sanitize(table.title)
        table.source = _sanitize(table.source)
        table.columns = _sanitize(table.columns)
        table.rows = _sanitize(table.rows)
        table.interpretation = _sanitize(table.interpretation)
    for figure in report.figures:
        figure.title = _sanitize(figure.title)
        figure.source = _sanitize(figure.source)
        figure.interpretation = _sanitize(figure.interpretation)
    return report


def _norm(data):
    if data is None:
        return {}
    if hasattr(data, "model_dump"):
        return data.model_dump()
    return data


def _pct(value: float | None, dec: int = 1) -> str:
    return "s/d" if value is None else f"{value * 100:.{dec}f} %"


def _num(value: float | None, dec: int = 2) -> str:
    return "s/d" if value is None else f"{value:,.{dec}f}"


def _sources_table(db: Session) -> TableBlock:
    sources = db.execute(select(Source).order_by(Source.code)).scalars().all()
    rows = [
        {
            "code": s.code,
            "name": s.name,
            "institution": s.institution,
            "access": ACCESS.get(s.access_type, s.access_type),
            "verify": VERIFY.get(s.verification_status, s.verification_status),
            "license": s.license or "sin declarar",
            "completeness": catalog_svc.metadata_completeness(s),
        }
        for s in sources
    ]
    verified = sum(1 for s in sources if s.verification_status == "verificada")
    completeness = [r["completeness"] for r in rows]
    return TableBlock(
        number=0,
        title=f"Catálogo de fuentes ({len(rows)})",
        columns=[
            {"key": "code", "label": "Código"},
            {"key": "name", "label": "Fuente"},
            {"key": "institution", "label": "Institución"},
            {"key": "access", "label": "Acceso"},
            {"key": "verify", "label": "Verificación"},
            {"key": "license", "label": "Licencia"},
            {"key": "completeness", "label": "Completitud", "percent": True},
        ],
        rows=rows,
        source="Catálogo M02 · completitud sobre campos obligatorios de la ficha.",
        interpretation={
            "resumen": f"{len(rows)} fuentes catalogadas; {verified} con acceso verificado y completitud media de {sum(completeness) / len(completeness) * 100:.0f} %.",
            "hallazgos": [
                f"{sum(1 for r in rows if r['verify'] != 'Verificada')} fuentes siguen pendientes de verificación.",
                f"{sum(1 for r in rows if r['license'] == 'sin declarar')} fuentes no declaran licencia.",
            ],
            "significado": "La ficha de metadatos determina si una fuente puede usarse en un análisis conjunto sin ambigüedad semántica o legal.",
            "limitaciones": ["La completitud mide campos llenos, no exactitud; el estado de verificación tiene fecha."],
        },
    )


def _exceedances_table(payload: dict) -> TableBlock:
    rows = [
        {
            "name": r["name"],
            "unit": r["unit"],
            "n": r["n"],
            "exceedances": r["exceedances"],
            "rate": r["rate"],
            "ci": f"{r['ci_low'] * 100:.1f} – {r['ci_high'] * 100:.1f} %",
        }
        for r in payload.get("rows", [])
    ]
    return TableBlock(
        number=0,
        title="Excedencias del ECA por parámetro",
        columns=[
            {"key": "name", "label": "Parámetro"},
            {"key": "unit", "label": "Unidad"},
            {"key": "n", "label": "Registros"},
            {"key": "exceedances", "label": "Excedencias"},
            {"key": "rate", "label": "Tasa", "percent": True},
            {"key": "ci", "label": "IC 95 %"},
        ],
        rows=rows,
        source="M10 · proporción sobre registros con umbral ECA · IC de Wilson.",
        interpretation=payload.get("interpretation") or {},
    )


def _eda_table(payload: dict) -> TableBlock:
    rows = [
        {
            "code": v["code"],
            "unit": v["unit"],
            "n": v["n"],
            "missing": v["missing_pct"] / 100,
            "median": v["median"],
            "p75": v["p75"],
            "outliers": v["outliers"],
        }
        for v in payload.get("variables", [])[:12]
    ]
    return TableBlock(
        number=0,
        title="Resumen descriptivo por variable",
        columns=[
            {"key": "code", "label": "Variable"},
            {"key": "unit", "label": "Unidad"},
            {"key": "n", "label": "Registros"},
            {"key": "missing", "label": "Faltantes", "percent": True},
            {"key": "median", "label": "Mediana"},
            {"key": "p75", "label": "P75"},
            {"key": "outliers", "label": "Atípicos"},
        ],
        rows=rows,
        source="M07 · atípicos por criterio 1,5 × IQR · hasta 12 variables.",
        interpretation=payload.get("interpretation") or {},
    )


def _models_table(result: dict) -> TableBlock:
    rows = []
    for name in MODEL_ORDER:
        payload = (result.get("models") or {}).get(name)
        if not payload:
            continue
        m = payload["metrics"]
        rows.append(
            {
                "model": name,
                "ap": m["average_precision"],
                "auc": m["roc_auc"],
                "bacc": m["balanced_accuracy"],
                "f1": m["f1"],
                "recall": m["recall"],
                "spec": m["specificity"],
                "brier": m["brier"],
            }
        )
    return TableBlock(
        number=0,
        title="Comparación de los modelos",
        columns=[
            {"key": "model", "label": "Modelo"},
            {"key": "ap", "label": "AP"},
            {"key": "auc", "label": "ROC-AUC"},
            {"key": "bacc", "label": "Bal. acc."},
            {"key": "f1", "label": "F1"},
            {"key": "recall", "label": "Recall"},
            {"key": "spec", "label": "Especificidad"},
            {"key": "brier", "label": "Brier"},
        ],
        rows=rows,
        source=f"M08 · {result['dataset']['test_rows']} registros de prueba (15 % final) · umbral 0,50.",
        interpretation=result.get("interpretation") or {},
    )


def _stats_table(result: dict) -> TableBlock:
    stats = result.get("stats") or {}
    mc = stats.get("mcnemar") or {}
    boot = stats.get("bootstrap_ap_difference") or {}
    rows = [
        {
            "test": "McNemar",
            "comparison": f"{result['comparison']['name']} vs. regresión logística",
            "value": f"{mc.get('a_only_correct')} / {mc.get('b_only_correct')}",
            "p": mc.get("p_value"),
        },
        {
            "test": "Bootstrap de AP",
            "comparison": result["comparison"]["name"] + " vs. regresión logística",
            "value": f"Δ = {boot.get('mean_difference'):+.3f}" if boot.get("mean_difference") is not None else "—",
            "p": boot.get("p_two_sided"),
        },
    ]
    fr = stats.get("friedman")
    if fr:
        rows.append({"test": "Friedman", "comparison": f"{fr['models']} modelos × {fr['blocks']} bloques", "value": f"χ² = {fr['statistic']:.2f}", "p": fr["p_value"]})
    for row in (stats.get("wilcoxon") or [])[:5]:
        rows.append({"test": "Wilcoxon (Holm)", "comparison": f"{row['a']} vs. {row['b']}", "value": "rangos", "p": row["p_holm"]})
    return TableBlock(
        number=0,
        title="Pruebas estadísticas",
        columns=[
            {"key": "test", "label": "Prueba"},
            {"key": "comparison", "label": "Comparación"},
            {"key": "value", "label": "Estadístico"},
            {"key": "p", "label": "p", "decimals": 4},
        ],
        rows=rows,
        source="M08 · α = 0,05 · McNemar exacto · bootstrap pareado · Holm para comparaciones múltiples.",
        interpretation={
            "resumen": f"Contraste principal: {result['comparison']['name']} frente a la regresión logística.",
            "hallazgos": [
                f"McNemar: p = {mc.get('p_value') if mc.get('p_value') is not None else 'no calculable'}.",
                f"Diferencia de AP: {boot.get('mean_difference'):+.3f} (IC 95 % {boot.get('low'):+.3f} a {boot.get('high'):+.3f})."
                if boot.get("mean_difference") is not None
                else "Sin estimación de diferencia de AP.",
            ],
            "significado": "Un valor p pequeño indica que la diferencia observada es difícil de explicar por azar, no que sea grande o útil en operación.",
            "limitaciones": ["El conjunto de prueba es único y temporal; otra partición puede cambiar el orden."],
        },
    )


def _shap_table(result: dict) -> TableBlock | None:
    shap = result.get("shap") or {}
    items = shap.get("global") or []
    if not items:
        return None
    return TableBlock(
        number=0,
        title=f"Contribución media de variables · {shap.get('explained_model', 'modelo')}",
        columns=[
            {"key": "feature", "label": "Variable"},
            {"key": "mean_abs_shap", "label": "|SHAP| medio", "decimals": 4},
            {"key": "mean_shap", "label": "SHAP medio", "decimals": 4},
        ],
        rows=items,
        source=f"M08 · {shap.get('method')} · la explicación corresponde a {shap.get('explained_model')}, no necesariamente al modelo seleccionado.",
        interpretation={
            "resumen": "Importancia media de cada variable en la probabilidad del modelo explicado.",
            "hallazgos": [f"Variable principal: {items[0]['feature']} (|SHAP| = {items[0]['mean_abs_shap']:.3f})."],
            "significado": "Permite verificar que el modelo se apoya en variables del dominio y detectar atajos artificiales.",
            "limitaciones": ["SHAP explica el modelo, no el fenómeno ambiental; el signo medio no implica causalidad."],
        },
    )


def _experiment(db: Session, experiment_id: str | None) -> dict | None:
    stmt = select(MLExperiment).where(MLExperiment.status == "completed").order_by(MLExperiment.created_at.desc())
    if experiment_id:
        try:
            import uuid

            stmt = stmt.where(MLExperiment.id == uuid.UUID(experiment_id))
        except ValueError:
            return None
    exp = db.execute(stmt.limit(1)).scalar_one_or_none()
    return exp.result if exp else None


def _target_variable(db: Session) -> str | None:
    variables = db.execute(
        select(Variable).where((Variable.eca_min.is_not(None)) | (Variable.eca_max.is_not(None))).order_by(Variable.code)
    ).scalars().all()
    if not variables:
        return None
    return "DBO5" if any(v.code == "DBO5" for v in variables) else variables[0].code


def build(
    db: Session,
    kind: str,
    *,
    username: str,
    origin: str = "all",
    source: str | None = None,
    basin: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    experiment_id: str | None = None,
) -> Report:
    if kind not in KINDS:
        raise ValueError(f"Tipo de informe desconocido: {kind}")
    filters = dash.Filters(origin=origin, source=source, basin=basin, date_from=date_from, date_to=date_to)
    summary = dash.summary(db, filters)
    k = summary["kpis"]
    origin_label = {"all": "todos", "synthetic": "sintéticos", "real": "reales"}.get(origin, origin)
    ts = None
    var_code = _target_variable(db)
    if var_code:
        ts = dash.timeseries(db, filters, var_code)

    report = Report(
        kind=kind,
        title=KINDS[kind],
        subtitle="PRJ-15 · Infraestructura interoperable de datos ambientales con IA explicable",
        generated_at=datetime.now(UTC),
        username=username,
        filters=[
            f"Origen: {origin_label}",
            f"Fuente: {source or 'todas'}",
            f"Cuenca: {basin or 'todas'}",
            f"Periodo: {date_from.date() if date_from else 'inicio'} → {date_to.date() if date_to else 'hoy'}",
        ],
        banner=(
            "Los datos de este informe son SINTÉTICOS: describen el funcionamiento del sistema, no el estado real del "
            "ambiente, y no constituyen evidencia científica."
            if (k.get("synthetic_share") or 0) > 0
            else None
        ),
        notes=[
            "Los umbrales ECA corresponden al DS N.° 004-2017-MINAM, categoría 3 D1 (riego de vegetales); no aplican a otros usos del agua.",
            "Las cifras provienen de ejecuciones registradas en la base de datos; cualquier tabla o figura puede reproducirse con los mismos filtros.",
        ],
    )

    exceed = dash.exceedances(db, filters)
    if kind == "operational":
        report.kpis = [
            {"label": "Observaciones", "value": f"{k['observations']:,}", "hint": f"{k['sources']} fuentes"},
            {"label": "Fuentes verificadas", "value": f"{k['sources_verified']} / {k['sources']}", "hint": "acceso comprobado"},
            {"label": "Completitud de metadatos", "value": _pct(k.get("metadata_completeness"), 0), "hint": "meta ≥ 90 %"},
            {"label": "Cobertura de linaje", "value": _pct(k.get("lineage_coverage"), 0), "hint": "observaciones con versión"},
        ]
        report.tables = [_sources_table(db), _exceedances_table(exceed)]
        report.figures = [
            FigureBlock(1, "Proporción de excedencias por parámetro", figures.exceedances(exceed["rows"]),
                        "M10 · IC 95 % de Wilson.", exceed.get("interpretation") or {}),
        ]
        if ts and ts.get("points"):
            report.figures.append(
                FigureBlock(2, f"Serie mensual de {ts['variable']['name']}", figures.timeseries(ts),
                            "M10 · agregación mensual en America/Lima.", ts.get("interpretation") or {})
            )

    elif kind == "management":
        report.kpis = [
            {"label": "Observaciones", "value": f"{k['observations']:,}", "hint": f"{k['stations']} estaciones"},
            {"label": "Excedencias ECA", "value": _pct(k.get("exceedance_rate"), 1), "hint": "IC 95 % " + (f"{k['exceedance_ci'][0] * 100:.1f}–{k['exceedance_ci'][1] * 100:.1f} %" if k.get("exceedance_ci") else "s/d")},
            {"label": "Completitud de metadatos", "value": _pct(k.get("metadata_completeness"), 0), "hint": "meta ≥ 90 %"},
            {"label": "Fuentes verificadas", "value": f"{k['sources_verified']} / {k['sources']}", "hint": "riesgo de acceso"},
        ]
        report.tables = [_exceedances_table(exceed), _sources_table(db)]
        if var_code:
            station_map = dash.station_map(db, filters, var_code)
            if station_map:
                report.figures.append(
                    FigureBlock(1, f"Estaciones y excedencias de {station_map['variable']['name']}",
                                figures.station_map(station_map), "M10 · WGS84, sin capa base.", station_map.get("interpretation") or {})
                )
        report.figures.append(
            FigureBlock(len(report.figures) + 1, "Proporción de excedencias por parámetro", figures.exceedances(exceed["rows"]),
                        "M10 · IC 95 % de Wilson.", exceed.get("interpretation") or {})
        )

    elif kind == "scientific":
        eda = eda_svc.summary(db, eda_svc.Filters(origin=origin, source=source, basin=basin, date_from=date_from, date_to=date_to))
        experiment = _experiment(db, experiment_id)
        report.kpis = [
            {"label": "Filas de modelado", "value": f"{experiment['dataset']['n_rows']:,}" if experiment else "sin experimento", "hint": "dataset sin fuga"},
            {"label": "Mejor modelo", "value": experiment["best_model"] if experiment else "—", "hint": "por average precision"},
            {"label": "AP / AUC", "value": f"{experiment['best_metrics']['average_precision']:.3f} / {experiment['best_metrics']['roc_auc']:.3f}" if experiment else "—", "hint": "conjunto de prueba"},
            {"label": "Observaciones EDA", "value": f"{eda['n_observations']:,}", "hint": f"{eda['n_variables']} variables"},
        ]
        report.tables = [_eda_table(eda)]
        if experiment:
            report.tables += [_models_table(experiment), _stats_table(experiment)]
            shap_table = _shap_table(experiment)
            if shap_table:
                report.tables.append(shap_table)
        if ts and ts.get("points"):
            report.figures.append(
                FigureBlock(1, f"Serie mensual de {ts['variable']['name']}", figures.timeseries(ts),
                            "M10 · agregación mensual en America/Lima.", ts.get("interpretation") or {})
            )
        if experiment:
            report.figures.append(
                FigureBlock(len(report.figures) + 1, "Matrices de confusión de los modelos",
                            figures.confusion(experiment, MODEL_ORDER), "M08 · conjunto de prueba · umbral 0,50.",
                            {"resumen": "Cada celda cuenta los casos reales y predichos; los falsos negativos son los no alertados.",
                             "hallazgos": [f"Mejor modelo: {experiment['best_model']}."],
                             "significado": "La matriz traduce las métricas a decisiones: cuántas excedencias se detectan y cuántas se pierden.",
                             "limitaciones": ["Umbral fijo 0,50."]})
            )
            report.figures.append(
                FigureBlock(len(report.figures) + 1, "Curvas ROC de los modelos", figures.roc(experiment, MODEL_ORDER),
                            "M08 · conjunto de prueba temporal.", {"resumen": "El AUC resume la capacidad de ordenar casos con y sin excedencia.",
                                                                   "hallazgos": [f"AUC del mejor modelo: {experiment['best_metrics']['roc_auc']:.3f}."],
                                                                   "significado": "Permite comparar modelos con independencia del umbral.",
                                                                   "limitaciones": ["Con clases desbalanceadas el AUC puede verse alto aunque la precisión sea baja; se reporta AP."]})
            )
        else:
            report.notes.append("No hay experimentos de IA registrados: el informe científico se limita al análisis exploratorio.")

    else:  # audit
        stmt = select(AuditEvent).order_by(AuditEvent.id.desc()).limit(200)
        if date_from:
            stmt = stmt.where(AuditEvent.started_at >= date_from)
        if date_to:
            stmt = stmt.where(AuditEvent.started_at < date_to)
        events = db.execute(stmt).scalars().all()
        chain = verify_chain(db)
        denied = sum(1 for e in events if e.outcome == "denied")
        failures = sum(1 for e in events if e.outcome == "failure")
        chain_label = "íntegra" if chain.ok else "rota"
        report.kpis = [
            {"label": "Eventos listados", "value": f"{len(events):,}", "hint": "máximo 200"},
            {"label": "Denegados", "value": f"{denied}", "hint": "permisos insuficientes", "tone": "norm"},
            {"label": "Fallos", "value": f"{failures}", "hint": "errores registrados"},
            {"label": "Cadena de hash", "value": chain_label, "hint": f"{chain.checked:,} eventos verificados"},
        ]
        rows = [
            {
                "started": e.started_at,
                "user": e.username or "—",
                "role": e.role or "—",
                "module": e.module,
                "operation": e.operation,
                "outcome": e.outcome,
                "status": e.status_code,
                "ms": e.duration_ms,
                "request": (e.request_id or "")[:10],
            }
            for e in events
        ]
        report.tables = [
            TableBlock(
                number=0,
                title="Eventos de bitácora",
                columns=[
                    {"key": "started", "label": "Inicio (UTC)"},
                    {"key": "user", "label": "Usuario"},
                    {"key": "role", "label": "Rol"},
                    {"key": "module", "label": "Módulo"},
                    {"key": "operation", "label": "Operación"},
                    {"key": "outcome", "label": "Resultado"},
                    {"key": "status", "label": "HTTP"},
                    {"key": "ms", "label": "ms"},
                    {"key": "request", "label": "Solicitud"},
                ],
                rows=rows,
                source="M12 · últimos 200 eventos del periodo, orden descendente.",
                interpretation={
                    "resumen": f"{len(events)} eventos; {denied} denegados y {failures} fallos. Verificación de cadena: {chain_label}.",
                    "hallazgos": [f"Se revisaron {chain.checked:,} eventos encadenados."],
                    "significado": "La bitácora permite reconstruir quién hizo qué y cuándo, incluida la entrada y salida de cada módulo.",
                    "limitaciones": ["El informe lista 200 eventos; para el universo completo use la exportación CSV."],
                },
            )
        ]
        report.notes.append(f"Verificación de cadena al generar el informe: {chain.detail}")

    for i, table in enumerate(report.tables, start=1):
        table.number = i
        table.interpretation = _norm(table.interpretation)
    for i, figure in enumerate(report.figures, start=1):
        figure.number = i
        figure.interpretation = _norm(figure.interpretation)
    return _sanitize_report(report)
