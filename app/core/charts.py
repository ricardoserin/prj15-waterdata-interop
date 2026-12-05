# Figuras estáticas de alta resolución (matplotlib). La versión interactiva llega en H3.
from __future__ import annotations

import io
from datetime import datetime

import matplotlib

matplotlib.use("Agg")

import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap, Normalize  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402

PAPER = "#F2F4F1"
SURFACE = "#FFFFFF"
INK = "#18262E"
INK_2 = "#4A5A63"
RULE = "#D5DBD6"
RIVER = "#1F6A86"
RIVER_WASH = "#E3EFF3"
NORM = "#B4421F"
NORM_WASH = "#F7E6DF"
OK = "#2F7D62"
OCHRE = "#A86F16"

RATE_CMAP = LinearSegmentedColormap.from_list("eca", [RIVER_WASH, RIVER, OCHRE, NORM])

plt.rcParams.update(
    {
        "figure.facecolor": SURFACE,
        "axes.facecolor": SURFACE,
        "savefig.facecolor": SURFACE,
        "font.family": "DejaVu Sans",
        "font.size": 9,
        "axes.titlesize": 11,
        "axes.titleweight": "bold",
        "axes.titlecolor": INK,
        "axes.labelcolor": INK_2,
        "axes.edgecolor": RULE,
        "axes.linewidth": 0.8,
        "axes.grid": True,
        "grid.color": "#E6EBE7",
        "grid.linewidth": 0.7,
        "xtick.color": INK_2,
        "ytick.color": INK_2,
        "xtick.labelsize": 8,
        "ytick.labelsize": 8,
        "legend.frameon": False,
        "legend.fontsize": 8,
        "figure.autolayout": False,
    }
)


def _clean(ax) -> None:
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.spines["left"].set_color(RULE)
    ax.spines["bottom"].set_color(RULE)


def _footer(fig, text: str) -> None:
    fig.text(0.01, 0.012, text, fontsize=6.6, color="#6F7D84", ha="left", va="bottom")


def _fmt_num(value: float, decimals: int = 2) -> str:
    if value is None:
        return "—"
    if abs(value) >= 1000:
        return f"{value:,.0f}"
    return f"{value:,.{decimals}f}"


def month_dates(points: list[dict]) -> list[datetime]:
    return [datetime.strptime(p["month"], "%Y-%m") for p in points]


# --------------------------------------------------------------------------- #
# Serie temporal con banda mín-máx, ECA y tendencia
# --------------------------------------------------------------------------- #
def timeseries(payload: dict) -> plt.Figure:
    var = payload["variable"]
    points = payload.get("points") or []
    fig, ax = plt.subplots(figsize=(9.6, 4.2))
    if not points:
        ax.text(0.5, 0.5, "Sin datos para los filtros seleccionados", ha="center", va="center", color=INK_2, fontsize=10)
        ax.set_axis_off()
        _footer(fig, "Fuente: PRJ-15 · datos normalizados. Sin registros.")
        return fig

    dates = month_dates(points)
    mean = np.array([p["mean"] for p in points], dtype=float)
    low = np.array([p["min"] for p in points], dtype=float)
    high = np.array([p["max"] for p in points], dtype=float)

    ax.fill_between(dates, low, high, color=RIVER_WASH, alpha=0.75, linewidth=0, label="Rango mín–máx del mes")
    ax.plot(dates, mean, color=RIVER, linewidth=1.8, label="Promedio mensual")

    over = [p for p in points if p.get("exceeds")]
    if over:
        ax.scatter(
            month_dates(over),
            [p["mean"] for p in over],
            s=26,
            color=NORM,
            zorder=5,
            edgecolor=SURFACE,
            linewidth=0.6,
            label="Mes por encima del ECA",
        )

    unit = var.get("canonical_unit", "")
    if var.get("eca_max") is not None:
        ax.axhline(var["eca_max"], color=NORM, linestyle=(0, (5, 3)), linewidth=1.1)
        ax.annotate(
            f"ECA máx {_fmt_num(var['eca_max'])} {unit}",
            xy=(1.0, var["eca_max"]),
            xycoords=("axes fraction", "data"),
            xytext=(-4, 4),
            textcoords="offset points",
            ha="right",
            fontsize=7.5,
            color=NORM,
        )
    if var.get("eca_min") is not None:
        ax.axhline(var["eca_min"], color=NORM, linestyle=(0, (5, 3)), linewidth=1.1)
        ax.annotate(
            f"ECA mín {_fmt_num(var['eca_min'])} {unit}",
            xy=(1.0, var["eca_min"]),
            xycoords=("axes fraction", "data"),
            xytext=(-4, -9),
            textcoords="offset points",
            ha="right",
            fontsize=7.5,
            color=NORM,
        )

    trend = payload.get("trend")
    if trend:
        direction = "ascendente" if trend["slope_per_year"] > 0 else "descendente"
        ax.text(
            0.012,
            0.965,
            f"Tendencia {direction}: {trend['slope_per_year']:+.3f} {unit}/año · τ = {trend['tau']:.2f} · p = {trend['p_value']:.3f}",
            transform=ax.transAxes,
            va="top",
            fontsize=7.6,
            color=INK_2,
            bbox={"boxstyle": "round,pad=0.35", "facecolor": SURFACE, "edgecolor": RULE, "linewidth": 0.6},
        )

    ax.set_title(f"{var['name']} · promedio mensual", loc="left", pad=12)
    ax.set_ylabel(f"{var['name']} ({unit})")
    ax.xaxis.set_major_locator(mdates.AutoDateLocator(minticks=4, maxticks=9))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
    for label in ax.get_xticklabels():
        label.set_rotation(0)
    ax.margins(x=0.01)
    ax.legend(loc="lower right", ncol=1)
    _clean(ax)
    fig.tight_layout(rect=(0, 0.035, 1, 1))
    n = sum(p.get("n", 0) for p in points)
    _footer(fig, f"Fuente: observaciones normalizadas del PRJ-15 · n = {n:,} registros mensuales · estación: {payload.get('_station') or 'todas'}")
    return fig


# --------------------------------------------------------------------------- #
# Excedencias por variable con IC de Wilson
# --------------------------------------------------------------------------- #
def exceedances(payload: dict) -> plt.Figure:
    rows = [r for r in (payload.get("rows") or []) if r.get("n")]
    fig, ax = plt.subplots(figsize=(9.6, 4.6))
    if not rows:
        ax.text(0.5, 0.5, "Ningún parámetro con umbral ECA en los filtros", ha="center", va="center", color=INK_2)
        ax.set_axis_off()
        _footer(fig, "Fuente: PRJ-15 · datos normalizados.")
        return fig

    rows = sorted(rows, key=lambda r: r["rate"])
    y = np.arange(len(rows))
    rates = np.array([r["rate"] * 100 for r in rows])
    err_low = rates - np.array([r["ci_low"] * 100 for r in rows])
    err_high = np.array([r["ci_high"] * 100 for r in rows]) - rates
    colors = [NORM if r["rate"] > 0 else OK for r in rows]

    ax.barh(y, rates, color=colors, alpha=0.9, height=0.62, zorder=2)
    ax.errorbar(rates, y, xerr=[np.clip(err_low, 0, None), np.clip(err_high, 0, None)], fmt="none", ecolor=INK_2, elinewidth=0.9, capsize=2.5, zorder=3)
    for yi, rate, hi in zip(y, rates, [r["ci_high"] * 100 for r in rows]):
        ax.text(max(hi, rate) + 1.4, yi, f"{rate:.1f} %", va="center", fontsize=7.8, color=INK_2)
    ax.set_yticks(y)
    ax.set_yticklabels([f"{r['name']}\n({r['unit']})" for r in rows], fontsize=7.6)
    ax.set_xlabel("Registros que exceden el ECA (%) · barra de error: IC 95 % (Wilson)")
    ax.set_xlim(0, max(10.0, max(r["ci_high"] * 100 for r in rows) * 1.18 + 2))
    ax.set_title("Proporción de excedencias por parámetro", loc="left", pad=10)
    ax.grid(axis="y", visible=False)
    ax.legend(
        handles=[Line2D([0], [0], color=NORM, lw=7, label="Con excedencias"), Line2D([0], [0], color=OK, lw=7, label="Sin excedencias")],
        loc="lower right",
    )
    _clean(ax)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    total = sum(r["n"] for r in rows)
    _footer(fig, f"Fuente: PRJ-15 · n = {total:,} registros con umbral ECA · IC calculado con el método de Wilson")
    return fig


# --------------------------------------------------------------------------- #
# Mapa de estaciones coloreado por tasa de excedencia
# --------------------------------------------------------------------------- #
def station_map(payload: dict) -> plt.Figure:
    var = payload.get("variable") or {}
    stations = payload.get("stations") or []
    fig, ax = plt.subplots(figsize=(9.6, 5.4))
    plotted = [s for s in stations if s.get("latitude") is not None and s.get("longitude") is not None]
    if not plotted:
        ax.text(0.5, 0.5, "Sin estaciones para los filtros seleccionados", ha="center", va="center", color=INK_2)
        ax.set_axis_off()
        return fig

    with_data = [s for s in plotted if s.get("exceedance_rate") is not None]
    without = [s for s in plotted if s.get("exceedance_rate") is None]

    if without:
        ax.scatter([s["longitude"] for s in without], [s["latitude"] for s in without], s=34, marker="x", color="#9AA7AD", linewidth=0.9, label="Sin datos en el periodo", zorder=3)
    if with_data:
        rates = np.array([s["exceedance_rate"] * 100 for s in with_data])
        sizes = 28 + 42 * np.sqrt(np.array([max(s.get("n", 1), 1) for s in with_data], dtype=float))
        norm = Normalize(vmin=0, vmax=max(5.0, float(rates.max())))
        sc = ax.scatter(
            [s["longitude"] for s in with_data],
            [s["latitude"] for s in with_data],
            c=rates,
            s=sizes,
            cmap=RATE_CMAP,
            norm=norm,
            edgecolor=SURFACE,
            linewidth=0.8,
            zorder=4,
        )
        cbar = fig.colorbar(sc, ax=ax, fraction=0.036, pad=0.02)
        cbar.set_label("Excedencias del periodo (%)", fontsize=7.8)
        cbar.ax.tick_params(labelsize=7)
        cbar.outline.set_edgecolor(RULE)
        top = sorted(with_data, key=lambda s: s["exceedance_rate"], reverse=True)[:2]
        for (s, (dx, dy)) in zip(top, [(12, 8), (-14, -18)]):
            ax.annotate(
                s["code"],
                (s["longitude"], s["latitude"]),
                xytext=(dx, dy),
                textcoords="offset points",
                fontsize=6.6,
                color=INK,
                arrowprops={"arrowstyle": "-", "color": "#8FA1A8", "linewidth": 0.6},
                bbox={"boxstyle": "round,pad=0.18", "facecolor": SURFACE, "edgecolor": RULE, "linewidth": 0.5, "alpha": 0.92},
            )

    ax.set_title(f"Estaciones y excedencias · {var.get('name', 'variable')}", loc="left", pad=10)
    ax.set_xlabel("Longitud (°)")
    ax.set_ylabel("Latitud (°)")
    ax.set_aspect("equal", adjustable="datalim")
    ax.margins(0.07)
    ax.grid(color="#E6EBE7", linewidth=0.6)
    ax.tick_params(labelsize=7)
    handles = [Line2D([0], [0], marker="o", color="none", markerfacecolor=RIVER, markeredgecolor=SURFACE, markersize=7, label="Estación (tamaño = n)"),
               Line2D([0], [0], marker="x", color="#9AA7AD", linestyle="none", markersize=6, label="Sin datos")]
    ax.legend(handles=handles, loc="lower left", fontsize=7)
    _clean(ax)
    fig.tight_layout(rect=(0, 0.035, 1, 1))
    _footer(fig, "Fuente: PRJ-15 · geometrías PostGIS · WGS84 (EPSG:4326) · sin capa base")
    return fig


def histogram(payload: dict) -> plt.Figure:
    """Histograma con mediana, media y umbrales ECA."""
    var = payload["variable"]
    bins = payload["bins"]
    stats = payload["stats"]
    fig, ax = plt.subplots(figsize=(9.6, 4.2))

    left = [b["low"] for b in bins]
    widths = [b["high"] - b["low"] for b in bins]
    heights = [b["count"] for b in bins]
    ax.bar(left, heights, width=widths, align="edge", color=RIVER, alpha=0.82, edgecolor=SURFACE, linewidth=0.4)

    unit = var.get("unit", "")
    ax.axvline(stats["median"], color=INK, linewidth=1.2, linestyle="-")
    ax.annotate(f"mediana {_fmt_num(stats['median'])}", (stats["median"], 1.0), xycoords=("data", "axes fraction"),
                xytext=(4, -12), textcoords="offset points", fontsize=7.2, color=INK)
    ax.axvline(stats["mean"], color=OCHRE, linewidth=1.1, linestyle=(0, (4, 3)))
    ax.annotate(f"media {_fmt_num(stats['mean'])}", (stats["mean"], 1.0), xycoords=("data", "axes fraction"),
                xytext=(4, -24), textcoords="offset points", fontsize=7.2, color=OCHRE)

    for value, label in ((var.get("eca_min"), "ECA mín"), (var.get("eca_max"), "ECA máx")):
        if value is not None:
            ax.axvline(value, color=NORM, linewidth=1.3, linestyle=(0, (5, 3)))
            ax.annotate(label, (value, 0.94), xycoords=("data", "axes fraction"), xytext=(4, 0),
                        textcoords="offset points", fontsize=7.2, color=NORM)

    ax.set_title(f"Distribución de {var['name']}", loc="left", pad=12)
    ax.set_xlabel(f"{var['name']} ({unit})")
    ax.set_ylabel("Frecuencia (n)")
    ax.grid(axis="x", visible=False)
    _clean(ax)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    _footer(fig, f"Fuente: PRJ-15 · n = {payload['n']:,} valores · atípicos 1.5 × IQR: {payload['outliers_total']} · histograma de {len(bins)} intervalos")
    return fig


def correlation_heatmap(payload: dict) -> plt.Figure:
    """Mapa de calor de Spearman con el coeficiente anotado."""
    codes = payload.get("codes") or []
    matrix = payload.get("matrix") or []
    if len(codes) < 2 or not matrix:
        fig, ax = plt.subplots(figsize=(7.2, 4.0))
        ax.text(0.5, 0.5, "Seleccione al menos dos variables con datos", ha="center", va="center", color=INK_2)
        ax.set_axis_off()
        return fig

    data = np.array([[np.nan if v is None else v for v in row] for row in matrix])
    size = max(5.6, 0.62 * len(codes) + 3.2)
    fig, ax = plt.subplots(figsize=(size, size * 0.86))
    cmap = LinearSegmentedColormap.from_list("corr", [NORM, SURFACE, RIVER])
    im = ax.imshow(data, cmap=cmap, vmin=-1, vmax=1, aspect="equal")

    ax.set_xticks(range(len(codes)))
    ax.set_yticks(range(len(codes)))
    ax.set_xticklabels(codes, rotation=35, ha="right", fontsize=7.6)
    ax.set_yticklabels(codes, fontsize=7.6)
    ax.grid(False)
    for i in range(len(codes)):
        for j in range(len(codes)):
            value = data[i, j]
            if np.isnan(value):
                continue
            ax.text(j, i, f"{value:.2f}", ha="center", va="center", fontsize=7.2,
                    color=SURFACE if abs(value) > 0.6 else INK)
    cbar = fig.colorbar(im, ax=ax, fraction=0.046, pad=0.03)
    cbar.set_label("ρ de Spearman", fontsize=7.6)
    cbar.outline.set_edgecolor(RULE)
    ax.set_title("Correlación entre variables", loc="left", pad=10)
    _clean(ax)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    _footer(fig, "Fuente: PRJ-15 · pares completos estación–fecha · valores entre −1 y 1")
    return fig


_SHORT = {
    "Regresión logística": "Reg. logística",
    "Random Forest": "Random Forest",
    "XGBoost": "XGBoost",
    "Híbrido A · soft voting": "Híbrido A · voting",
    "Híbrido B · stacking": "Híbrido B · stacking",
}


MODEL_ORDER = [
    "Regresión logística", "Random Forest", "XGBoost", "LightGBM", "SVM", "MLP",
    "Híbrido A · soft voting", "Híbrido B · stacking",
]


def _short(name: str) -> str:
    return _SHORT.get(name, name)


def _ordered(result: dict) -> list[tuple[str, dict]]:
    models = result.get("models") or {}
    known = [(n, models[n]) for n in MODEL_ORDER if n in models]
    extra = [(n, v) for n, v in models.items() if n not in MODEL_ORDER]
    return known + extra


def confusion_matrices(result: dict) -> plt.Figure:
    """Cinco matrices de confusión en mapas de calor."""
    models = result.get("models") or {}
    ordered = _ordered(result)[:8]
    names = [n for n, _ in ordered]
    cols = 3
    rows = (len(names) + cols - 1) // cols or 1
    fig, axes = plt.subplots(rows, cols, figsize=(10.2, 3.3 * rows))
    axes = np.atleast_1d(axes).ravel()
    for ax in axes:
        ax.set_axis_off()
    vmax = max((v["metrics"]["confusion"]["tp"] + v["metrics"]["confusion"]["fn"]) for _, v in ordered) if ordered else 1
    for ax, (name, payload) in zip(axes, ordered):
        c = payload["metrics"]["confusion"]
        matrix = np.array([[c["tn"], c["fp"]], [c["fn"], c["tp"]]], dtype=float)
        ax.set_axis_on()
        im = ax.imshow(matrix, cmap=LinearSegmentedColormap.from_list("cm", [SURFACE, RIVER]), vmin=0, vmax=max(vmax, 1))
        for i in range(2):
            for j in range(2):
                ax.text(j, i, f"{int(matrix[i, j])}", ha="center", va="center", fontsize=10,
                        color=SURFACE if matrix[i, j] > 0.6 * vmax else INK)
        ax.set_xticks([0, 1], labels=["Pred. 0", "Pred. 1"], fontsize=7)
        ax.set_yticks([0, 1], labels=["Real 0", "Real 1"], fontsize=7)
        ax.set_title(_short(name), fontsize=9, pad=6)
        ax.grid(False)
        for spine in ax.spines.values():
            spine.set_visible(False)
    fig.suptitle("Matrices de confusión sobre el conjunto de prueba", x=0.01, ha="left", fontsize=11, fontweight="bold", color=INK)
    fig.tight_layout(rect=(0, 0.02, 1, 0.94))
    _footer(fig, "Fuente: PRJ-15 · umbral 0,50 · filas: realidad; columnas: predicción")
    return fig


def roc_curves(result: dict) -> plt.Figure:
    models = result.get("models") or {}
    fig, ax = plt.subplots(figsize=(8.4, 5.2))
    colors = [RIVER, NORM, OCHRE, OK, "#6A4C93", "#C0392B", "#1F618D", "#7D6608"]
    for (name, data), color in zip(_ordered(result), colors):
        pts = data["metrics"].get("roc_curve") or []
        if len(pts) < 2:
            continue
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        ax.plot(xs, ys, color=color, linewidth=1.7, label=f"{_short(name)} · AUC {data['metrics']['roc_auc']:.3f}")
    ax.plot([0, 1], [0, 1], color="#9AA7AD", linewidth=1, linestyle=(0, (4, 3)), label="Azar (AUC 0,500)")
    ax.set_xlabel("Tasa de falsos positivos (1 − especificidad)")
    ax.set_ylabel("Tasa de verdaderos positivos (sensibilidad)")
    ax.set_title("Curvas ROC · comparación de los modelos", loc="left", pad=10)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1.01)
    ax.legend(loc="lower right", fontsize=7.6)
    _clean(ax)
    fig.tight_layout(rect=(0, 0.035, 1, 1))
    _footer(fig, "Fuente: PRJ-15 · conjunto de prueba temporal · AUC calculado sobre probabilidades")
    return fig


def pr_curves(result: dict) -> plt.Figure:
    models = result.get("models") or {}
    fig, ax = plt.subplots(figsize=(8.4, 5.2))
    colors = [RIVER, NORM, OCHRE, OK, "#6A4C93", "#C0392B", "#1F618D", "#7D6608"]
    positives = 0.0
    for (name, data), color in zip(_ordered(result), colors):
        pts = data["metrics"].get("pr_curve") or []
        if len(pts) < 2:
            continue
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        ax.plot(xs, ys, color=color, linewidth=1.7, label=f"{_short(name)} · AP {data['metrics']['average_precision']:.3f}")
    base = result.get("dataset", {}).get("positive_rate")
    if base:
        positives = base
        ax.axhline(base, color="#9AA7AD", linewidth=1, linestyle=(0, (4, 3)), label=f"Prevalencia ({base:.3f})")
    ax.set_xlabel("Exhaustividad (recall)")
    ax.set_ylabel("Precisión")
    ax.set_title("Curvas precisión–exhaustividad", loc="left", pad=10)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1.01)
    ax.legend(loc="upper right", fontsize=7.6)
    _clean(ax)
    fig.tight_layout(rect=(0, 0.035, 1, 1))
    _footer(fig, "Fuente: PRJ-15 · AP = average precision · línea punteada: prevalencia del conjunto")
    return fig


def cv_box(result: dict) -> plt.Figure:
    models = result.get("models") or {}
    fig, ax = plt.subplots(figsize=(8.6, 4.4))
    names, data = [], []
    for name, payload in _ordered(result):
        folds = payload.get("cv", {}).get("folds") or []
        if folds:
            names.append(_short(name))
            data.append([f["average_precision"] for f in folds])
    if not data:
        ax.text(0.5, 0.5, "Sin resultados de validación cruzada", ha="center", va="center", color=INK_2)
        ax.set_axis_off()
        return fig
    box = ax.boxplot(data, tick_labels=names, patch_artist=True, widths=0.55, medianprops={"color": INK, "linewidth": 1.4})
    for patch, color in zip(box["boxes"], [RIVER, NORM, OCHRE, OK, "#6A4C93"]):
        patch.set_facecolor(color)
        patch.set_alpha(0.35)
        patch.set_edgecolor(color)
    ax.set_ylabel("Average precision por fold")
    ax.set_title("Estabilidad de la validación cruzada temporal", loc="left", pad=10)
    ax.tick_params(axis="x", labelsize=7.6)
    _clean(ax)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    _footer(fig, "Fuente: PRJ-15 · TimeSeriesSplit (5 bloques temporales) sobre el conjunto de entrenamiento")
    return fig


def shap_bar(result: dict) -> plt.Figure:
    items = (result.get("shap") or {}).get("global") or []
    fig, ax = plt.subplots(figsize=(8.8, 4.8))
    if not items:
        ax.text(0.5, 0.5, "Explicaciones no disponibles", ha="center", va="center", color=INK_2)
        ax.set_axis_off()
        return fig
    items = items[::-1]
    names = [i["feature"] for i in items]
    values = [i["mean_abs_shap"] for i in items]
    colors = [NORM if i["mean_shap"] > 0 else RIVER for i in items]
    ax.barh(names, values, color=colors, alpha=0.9, height=0.65)
    for y, value in enumerate(values):
        ax.text(value + max(values) * 0.01, y, f"{value:.3f}", va="center", fontsize=7.2, color=INK_2)
    ax.set_xlabel("Contribución media |SHAP| (impacto sobre la probabilidad)")
    ax.set_title(f"Explicabilidad global · {result.get('shap', {}).get('explained_model', result.get('best_model', 'modelo'))}", loc="left", pad=10)
    ax.tick_params(axis="y", labelsize=7.6)
    ax.grid(axis="y", visible=False)
    ax.legend(
        handles=[Line2D([0], [0], color=NORM, lw=7, label="Contribución media positiva"), Line2D([0], [0], color=RIVER, lw=7, label="Contribución media negativa")],
        loc="lower right",
        fontsize=7.2,
    )
    _clean(ax)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    _footer(fig, f"Fuente: PRJ-15 · {(result.get('shap') or {}).get('method', '')} · media sobre la muestra de explicación")
    return fig


def permutation_bar(result: dict) -> plt.Figure:
    items = (result.get("explanations") or {}).get("permutation") or []
    fig, ax = plt.subplots(figsize=(8.8, 4.6))
    if not items:
        ax.text(0.5, 0.5, "Importancia por permutación no disponible", ha="center", va="center", color=INK_2)
        ax.set_axis_off()
        return fig
    items = items[::-1]
    names = [i["feature"] for i in items]
    values = [i["mean"] for i in items]
    errors = [i["std"] for i in items]
    colors = [NORM if v > 0 else RIVER for v in values]
    ax.barh(names, values, xerr=errors, color=colors, alpha=0.9, height=0.62, capsize=2.5, error_kw={"ecolor": INK_2, "elinewidth": 0.8})
    ax.axvline(0, color="#9AA7AD", linewidth=0.8)
    ax.set_xlabel("Disminución de average precision al permutar la variable")
    ax.set_title("Importancia por permutación (con desviación estándar)", loc="left", pad=10)
    ax.tick_params(axis="y", labelsize=7.6)
    ax.grid(axis="y", visible=False)
    _clean(ax)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    _footer(fig, "Fuente: M08 · 10 permutaciones sobre el conjunto de prueba · valores negativos indican ruido")
    return fig


def pdp_curves(result: dict) -> plt.Figure:
    pdp = (result.get("explanations") or {}).get("pdp") or []
    n = len(pdp)
    if n == 0:
        fig, ax = plt.subplots(figsize=(7.2, 3.4))
        ax.text(0.5, 0.5, "Dependence plots no disponibles", ha="center", va="center", color=INK_2)
        ax.set_axis_off()
        return fig
    fig, axes = plt.subplots(1, n, figsize=(3.4 * n, 3.2))
    axes = np.atleast_1d(axes)
    for ax, item in zip(axes, pdp):
        ax.plot(item["grid"], item["values"], color=RIVER, linewidth=1.6)
        ax.fill_between(item["grid"], item["values"], color=RIVER, alpha=0.12)
        ax.set_title(item["feature"], fontsize=9, pad=6)
        ax.set_xlabel("Valor de la variable")
        ax.set_ylabel("Probabilidad predicha" if ax is axes[0] else "")
        ax.tick_params(labelsize=6.8)
        ax.grid(color="#E6EBE7", linewidth=0.6)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
    fig.suptitle("Dependence plots (PDP) de las variables principales", x=0.01, ha="left", fontsize=10, fontweight="bold", color=INK)
    fig.tight_layout(rect=(0, 0.03, 1, 0.92))
    _footer(fig, "Fuente: M08 · efecto marginal promedio de cada variable · suponiendo las demás fijas")
    return fig


def optuna_history(result: dict) -> plt.Figure:
    trials = (result.get("tuning") or {}).get("trials") or []
    fig, ax = plt.subplots(figsize=(8.8, 4.4))
    if not trials:
        ax.text(0.5, 0.5, "Sin historial de optimización", ha="center", va="center", color=INK_2)
        ax.set_axis_off()
        return fig
    folds = sorted({t["fold"] for t in trials})
    palette = [RIVER, NORM, OCHRE, OK, "#6A4C93"]
    for fold in folds:
        subset = [t for t in trials if t["fold"] == fold]
        subset.sort(key=lambda t: t["trial"])
        xs = [t["trial"] for t in subset]
        ys = [t["value"] for t in subset]
        ax.plot(xs, ys, marker="o", markersize=3, linewidth=1.1, color=palette[(fold - 1) % len(palette)], label=f"Fold {fold}")
    best = max(trials, key=lambda t: t["value"])
    ax.axhline(best["value"], color=INK, linestyle=(0, (4, 3)), linewidth=0.9)
    ax.annotate(f"mejor {best['value']:.3f}", (0, best["value"]), xycoords=("axes fraction", "data"), xytext=(4, 4), textcoords="offset points", fontsize=7, color=INK)
    ax.set_xlabel("Trial dentro del fold")
    ax.set_ylabel("Average precision (inner folds)")
    ax.set_title("Historial de optimización Optuna (por fold externo)", loc="left", pad=10)
    ax.legend(loc="lower right", fontsize=7)
    _clean(ax)
    fig.tight_layout(rect=(0, 0.035, 1, 1))
    _footer(fig, f"Fuente: M08 · {len(trials)} trials completados · {len(folds)} folds externos × 3 inner folds")
    return fig


def optuna_importance(result: dict) -> plt.Figure:
    trials = (result.get("tuning") or {}).get("trials") or []
    fig, ax = plt.subplots(figsize=(8.4, 4.0))
    if len(trials) < 5:
        ax.text(0.5, 0.5, "Muy pocos trials para estimar importancia", ha="center", va="center", color=INK_2)
        ax.set_axis_off()
        return fig
    frame = pd.DataFrame(trials)
    params = [c for c in frame.columns if c not in ("fold", "trial", "value")]
    correlation = {}
    for param in params:
        numeric = pd.to_numeric(frame[param], errors="coerce")
        correlation[param] = numeric.corr(pd.to_numeric(frame["value"], errors="coerce"), method="pearson")
    items = sorted(correlation.items(), key=lambda kv: abs(kv[1]), reverse=True)
    items = [i for i in items if i[1] == i[1]]  # descarta NaN
    names = [i[0] for i in items][::-1]
    values = [i[1] for i in items][::-1]
    ax.barh(names, values, color=[NORM if v > 0 else RIVER for v in values], alpha=0.9, height=0.6)
    ax.axvline(0, color="#9AA7AD", linewidth=0.8)
    ax.set_xlabel("Correlación (Pearson) entre el hiperparámetro y la métrica")
    ax.set_title("Importancia de hiperparámetros (proxy por correlación)", loc="left", pad=10)
    ax.tick_params(axis="y", labelsize=7.6)
    ax.grid(axis="y", visible=False)
    _clean(ax)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    _footer(fig, "Fuente: M08 · aproximación sin Optuna en la interfaz; la importancia exacta se calcula en el backend")
    return fig


def save_bytes(fig: plt.Figure, fmt: str) -> bytes:
    buffer = io.BytesIO()
    kwargs = {"format": fmt, "bbox_inches": "tight", "facecolor": SURFACE}
    if fmt in ("png", "jpg"):
        kwargs["dpi"] = 600
    fig.savefig(buffer, **kwargs)
    return buffer.getvalue()


def save_all(fig: plt.Figure) -> dict[str, bytes]:
    """PNG 600 dpi, SVG vectorial y PDF en una sola pasada; cierra la figura."""
    try:
        return {fmt: save_bytes(fig, fmt) for fmt in ("png", "svg", "pdf")}
    finally:
        plt.close(fig)
