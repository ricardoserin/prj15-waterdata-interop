"""Figuras para los informes (matplotlib, sin interfaz)."""

from __future__ import annotations

import io
import threading
from datetime import datetime

import matplotlib

matplotlib.use("Agg")

import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402

INK = "#18262E"
INK2 = "#4A5A63"
RULE = "#D5DBD6"
RIVER = "#1F6A86"
WASH = "#E3EFF3"
NORM = "#B4421F"
OK = "#2F7D62"
OCHRE = "#A86F16"

_LOCK = threading.Lock()

plt.rcParams.update(
    {
        "font.family": "DejaVu Sans",
        "font.size": 8.5,
        "axes.titlesize": 10,
        "axes.titleweight": "bold",
        "axes.titlecolor": INK,
        "axes.labelcolor": INK2,
        "axes.edgecolor": RULE,
        "axes.grid": True,
        "grid.color": "#E6EBE7",
        "grid.linewidth": 0.6,
        "xtick.color": INK2,
        "ytick.color": INK2,
        "xtick.labelsize": 7.2,
        "ytick.labelsize": 7.2,
        "legend.frameon": False,
        "legend.fontsize": 7,
        "figure.facecolor": "white",
        "savefig.facecolor": "white",
    }
)


def _png(fig, width_in: float = 7.2) -> bytes:
    fig.set_size_inches(width_in, fig.get_size_inches()[1] * width_in / fig.get_size_inches()[0])
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=220, bbox_inches="tight")
    plt.close(fig)
    return buf.getvalue()


def _clean(ax) -> None:
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)


def exceedances(rows: list[dict]) -> bytes:
    with _LOCK:
        rows = [r for r in rows if r.get("n")]
        fig, ax = plt.subplots(figsize=(7.4, 4.0))
        if not rows:
            ax.text(0.5, 0.5, "Sin excedencias en el periodo", ha="center", va="center", color=INK2)
            ax.set_axis_off()
            return _png(fig)
        rows = sorted(rows, key=lambda r: r["rate"])
        y = np.arange(len(rows))
        rates = np.array([r["rate"] * 100 for r in rows])
        low = rates - np.array([r["ci_low"] * 100 for r in rows])
        high = np.array([r["ci_high"] * 100 for r in rows]) - rates
        ax.barh(y, rates, color=[NORM if r["rate"] > 0 else OK for r in rows], height=0.62, alpha=0.9)
        ax.errorbar(rates, y, xerr=[np.clip(low, 0, None), np.clip(high, 0, None)], fmt="none", ecolor=INK2, elinewidth=0.8, capsize=2)
        for yi, rate in zip(y, rates):
            ax.text(rate + 1.2, yi, f"{rate:.1f} %", va="center", fontsize=6.8, color=INK2)
        ax.set_yticks(y)
        ax.set_yticklabels([f"{r['name']} ({r['unit']})" for r in rows], fontsize=6.8)
        ax.set_xlabel("Registros que exceden el ECA (%) · IC 95 % (Wilson)")
        ax.set_title("Proporción de excedencias por parámetro", loc="left")
        ax.grid(axis="y", visible=False)
        _clean(ax)
        fig.tight_layout()
        return _png(fig)


def timeseries(payload: dict) -> bytes:
    with _LOCK:
        var = payload.get("variable") or {}
        points = payload.get("points") or []
        fig, ax = plt.subplots(figsize=(7.4, 3.6))
        if not points:
            ax.text(0.5, 0.5, "Sin datos para el periodo", ha="center", va="center", color=INK2)
            ax.set_axis_off()
            return _png(fig)
        dates = [datetime.strptime(p["month"], "%Y-%m") for p in points]
        mean = np.array([p["mean"] for p in points])
        low = np.array([p["min"] for p in points])
        high = np.array([p["max"] for p in points])
        ax.fill_between(dates, low, high, color=WASH, linewidth=0, label="Rango mín–máx")
        ax.plot(dates, mean, color=RIVER, linewidth=1.5, label="Promedio mensual")
        over = [p for p in points if p.get("exceeds")]
        if over:
            ax.scatter(
                [datetime.strptime(p["month"], "%Y-%m") for p in over],
                [p["mean"] for p in over],
                s=18,
                color=NORM,
                zorder=4,
                label="Sobre el ECA",
                edgecolor="white",
                linewidth=0.5,
            )
        for value, label in ((var.get("eca_max"), "ECA máx"), (var.get("eca_min"), "ECA mín")):
            if value is not None:
                ax.axhline(value, color=NORM, linestyle=(0, (5, 3)), linewidth=1)
                ax.annotate(f"{label} {value:,.2f}", (1.0, value), xycoords=("axes fraction", "data"), xytext=(-2, 3),
                            textcoords="offset points", ha="right", fontsize=6.4, color=NORM)
        trend = payload.get("trend")
        if trend:
            ax.text(
                0.01,
                0.96,
                f"Tendencia {'ascendente' if trend['slope_per_year'] > 0 else 'descendente'}: "
                f"{trend['slope_per_year']:+.3f}/año · τ = {trend['tau']:.2f} · p = {trend['p_value']:.3f}",
                transform=ax.transAxes,
                va="top",
                fontsize=6.6,
                color=INK2,
            )
        ax.set_ylabel(f"{var.get('name', 'Variable')} ({var.get('canonical_unit', '')})")
        ax.set_title(f"Serie mensual · {var.get('name', '')}", loc="left")
        ax.xaxis.set_major_locator(mdates.AutoDateLocator(minticks=4, maxticks=8))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
        ax.legend(loc="lower right")
        _clean(ax)
        fig.tight_layout()
        return _png(fig)


def station_map(payload: dict) -> bytes:
    with _LOCK:
        var = payload.get("variable") or {}
        stations = [s for s in (payload.get("stations") or []) if s.get("latitude") is not None]
        fig, ax = plt.subplots(figsize=(6.4, 5.0))
        if not stations:
            ax.text(0.5, 0.5, "Sin estaciones", ha="center", va="center", color=INK2)
            ax.set_axis_off()
            return _png(fig)
        with_data = [s for s in stations if s.get("exceedance_rate") is not None]
        without = [s for s in stations if s.get("exceedance_rate") is None]
        if without:
            ax.scatter([s["longitude"] for s in without], [s["latitude"] for s in without], s=20, marker="x", color="#9AA7AD", linewidth=0.8, label="Sin datos")
        if with_data:
            rates = np.array([s["exceedance_rate"] * 100 for s in with_data])
            cmap = LinearSegmentedColormap.from_list("eca", [WASH, RIVER, OCHRE, NORM])
            sc = ax.scatter(
                [s["longitude"] for s in with_data],
                [s["latitude"] for s in with_data],
                c=rates,
                s=26 + 34 * np.sqrt(np.array([max(s.get("n", 1), 1) for s in with_data], dtype=float)),
                cmap=cmap,
                edgecolor="white",
                linewidth=0.6,
            )
            cbar = fig.colorbar(sc, ax=ax, fraction=0.04, pad=0.02)
            cbar.set_label("Excedencias (%)", fontsize=6.8)
            cbar.ax.tick_params(labelsize=6.2)
            cbar.outline.set_edgecolor(RULE)
        ax.set_title(f"Estaciones · {var.get('name', 'variable')}", loc="left")
        ax.set_xlabel("Longitud (°)")
        ax.set_ylabel("Latitud (°)")
        ax.set_aspect("equal", adjustable="datalim")
        ax.margins(0.08)
        ax.legend(loc="lower left", fontsize=6.4)
        _clean(ax)
        fig.tight_layout()
        return _png(fig)


def confusion(result: dict, order: list[str]) -> bytes:
    with _LOCK:
        models = result.get("models") or {}
        names = [n for n in order if n in models]
        cols = 4
        rows = (len(names) + cols - 1) // cols or 1
        fig, axes = plt.subplots(rows, cols, figsize=(7.4, 1.9 * rows))
        axes = np.atleast_1d(axes).ravel()
        for ax in axes:
            ax.set_axis_off()
        vmax = max(v["metrics"]["confusion"]["tp"] + v["metrics"]["confusion"]["fn"] for v in models.values())
        for ax, name in zip(axes, names):
            c = models[name]["metrics"]["confusion"]
            matrix = np.array([[c["tn"], c["fp"]], [c["fn"], c["tp"]]], dtype=float)
            ax.set_axis_on()
            ax.imshow(matrix, cmap=LinearSegmentedColormap.from_list("cm", ["#FFFFFF", RIVER]), vmin=0, vmax=max(vmax, 1))
            for i in range(2):
                for j in range(2):
                    ax.text(j, i, f"{int(matrix[i, j])}", ha="center", va="center", fontsize=7,
                            color="white" if matrix[i, j] > 0.6 * vmax else INK)
            ax.set_xticks([0, 1], labels=["P0", "P1"], fontsize=6)
            ax.set_yticks([0, 1], labels=["R0", "R1"], fontsize=6)
            ax.set_title(name.replace("Regresión logística", "Logística").replace("Híbrido ", "H."), fontsize=7, pad=4)
            ax.grid(False)
        fig.tight_layout()
        return _png(fig)


def roc(result: dict, order: list[str]) -> bytes:
    with _LOCK:
        fig, ax = plt.subplots(figsize=(5.6, 3.8))
        colors = [RIVER, NORM, OCHRE, OK, "#6A4C93", "#C0392B", "#1F618D", "#7D6608"]
        models = result.get("models") or {}
        for name, color in zip([n for n in order if n in models], colors):
            pts = models[name]["metrics"].get("roc_curve") or []
            if len(pts) < 2:
                continue
            ax.plot([p[0] for p in pts], [p[1] for p in pts], color=color, linewidth=1.4,
                    label=f"{name} · {models[name]['metrics']['roc_auc']:.3f}")
        ax.plot([0, 1], [0, 1], color="#9AA7AD", linestyle=(0, (4, 3)), linewidth=0.8)
        ax.set_xlabel("Falsos positivos")
        ax.set_ylabel("Verdaderos positivos")
        ax.set_title("Curvas ROC", loc="left")
        ax.legend(loc="lower right", fontsize=5.8)
        ax.set_xlim(0, 1)
        ax.set_ylim(0, 1.01)
        _clean(ax)
        fig.tight_layout()
        return _png(fig)
