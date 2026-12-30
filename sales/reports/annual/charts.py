# sales/reports/annual/charts.py
"""Графики годового отчёта (SVG, строгий деловой стиль)."""
from __future__ import annotations

import io

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402
from pathlib import Path  # noqa: E402

from .metrics import MONTHS_SHORT  # noqa: E402

ACCENT = "#7a1f2b"
INK = "#1f1f1f"
MUTED = "#8a8a8a"
LIGHT = "#cfc8c0"
GRID = "#e6e2dc"
GREYS = ["#d9d3cc", "#bdb5ac", "#9c938a", "#6f675f"]

_FONTS = Path(__file__).resolve().parent / "static" / "fonts"
_FAMILY = "DejaVu Serif"
for _f in ("PTSerif-Regular.ttf", "PTSerif-Bold.ttf"):
    try:
        font_manager.fontManager.addfont(str(_FONTS / _f))
        _FAMILY = "PT Serif Report"
    except Exception:  # noqa: BLE001
        pass

plt.rcParams.update({
    "font.family": _FAMILY, "font.size": 8, "svg.fonttype": "path",
    "axes.edgecolor": INK, "axes.linewidth": 0.6, "axes.labelcolor": INK,
    "xtick.color": INK, "ytick.color": MUTED, "xtick.major.size": 0, "ytick.major.size": 0,
})


def _mln(v, _pos=None):
    return f"{v / 1e6:.0f}".replace(".", ",") if abs(v) >= 1e6 or v == 0 else f"{v / 1e6:.1f}".replace(".", ",")


def _svg(fig) -> str:
    buf = io.StringIO()
    fig.savefig(buf, format="svg", bbox_inches="tight", transparent=True)
    plt.close(fig)
    s = buf.getvalue()
    return s[s.find("<svg"):]


def _style(ax):
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.yaxis.grid(True, color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)
    ax.yaxis.set_major_formatter(FuncFormatter(_mln))


def months_compare(months: list[dict], y_cur: int, y_prev: int, key="net", width=7.2, height=1.75) -> str:
    """Столбцы по месяцам: прошлый год (серый) и текущий (акцент)."""
    fig, ax = plt.subplots(figsize=(width, height))
    xs = range(12)
    prev = [r[f"{key}_prev"] or 0 for r in months]
    cur = [r[f"{key}_cur"] if r[f"{key}_cur"] is not None else 0 for r in months]
    ax.bar([x - 0.2 for x in xs], prev, width=0.38, color=LIGHT, label=str(y_prev))
    ax.bar([x + 0.2 for x in xs], cur, width=0.38, color=ACCENT, label=str(y_cur))
    ax.set_xticks(list(xs), MONTHS_SHORT)
    _style(ax)
    ax.legend(frameon=False, loc="lower left", bbox_to_anchor=(0, 1.0), ncol=2, fontsize=8)
    return _svg(fig)


def years_lines(monthly: dict[int, list], y_cur: int, width=7.2, height=2.3) -> str:
    """Отгрузки по месяцам, линия на каждый год; текущий год выделен."""
    fig, ax = plt.subplots(figsize=(width, height))
    others = [y for y in sorted(monthly) if y != y_cur]
    for i, y in enumerate(others):
        vals = monthly[y]
        shade = GREYS[max(0, len(GREYS) - len(others) + i)] if len(others) <= len(GREYS) else MUTED
        ax.plot(range(12), [v if v is not None else float("nan") for v in vals], color=shade, linewidth=1.2,
                label=str(y))
    vals = monthly[y_cur]
    ax.plot(range(12), [v if v is not None else float("nan") for v in vals], color=ACCENT, linewidth=2.2,
            marker="o", markersize=3, label=str(y_cur))
    ax.set_xticks(range(12), MONTHS_SHORT)
    _style(ax)
    ax.legend(frameon=False, loc="lower left", bbox_to_anchor=(0, 1.0), ncol=len(monthly), fontsize=8)
    return _svg(fig)


def years_bars(years: list[dict], y_cur: int, key="net", width=3.4, height=2.3) -> str:
    """Итог по годам; текущий год — акцент и пометка «по дату»."""
    fig, ax = plt.subplots(figsize=(width, height))
    ys = [r["year"] for r in years]
    vals = [r[key] or 0 for r in years]
    bars = ax.bar([str(y) for y in ys], vals, width=0.6,
                  color=[ACCENT if y == y_cur else LIGHT for y in ys])
    for b, v in zip(bars, vals):
        ax.text(b.get_x() + b.get_width() / 2, v, _mln(v), ha="center", va="bottom", fontsize=8, color=INK)
    _style(ax)
    ax.spines["bottom"].set_visible(True)
    ax.set_yticks([])
    ax.yaxis.grid(False)
    return _svg(fig)


def stores_compare(stores: list[dict], y_cur: int, y_prev: int, width=7.2, height=None) -> str:
    """Горизонтальные столбцы по подразделениям: прошлый и текущий год."""
    rows = [r for r in stores if r["net_cur"] or r["net_prev"]][:10][::-1]
    h = height or max(1.8, 0.32 * len(rows) + 0.6)
    fig, ax = plt.subplots(figsize=(width, h))
    ys = range(len(rows))
    ax.barh([y + 0.2 for y in ys], [r["net_prev"] for r in rows], height=0.38, color=LIGHT, label=str(y_prev))
    ax.barh([y - 0.2 for y in ys], [r["net_cur"] for r in rows], height=0.38, color=ACCENT, label=str(y_cur))
    ax.set_yticks(list(ys), [r["name"] for r in rows])
    for side in ("top", "right", "bottom"):
        ax.spines[side].set_visible(False)
    ax.xaxis.grid(True, color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)
    ax.xaxis.set_major_formatter(FuncFormatter(_mln))
    ax.tick_params(axis="y", colors=INK)
    h_, l_ = ax.get_legend_handles_labels()
    ax.legend(h_[::-1], l_[::-1], frameon=False, loc="lower left", bbox_to_anchor=(0, 1.0), ncol=2, fontsize=8)
    return _svg(fig)
