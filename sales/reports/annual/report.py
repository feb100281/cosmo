# sales/reports/annual/report.py
"""Сборка годового отчёта: данные → показатели → PDF."""
from __future__ import annotations

from datetime import date

from . import config as C
from . import data, metrics, render


def _norm(v) -> str:
    return " ".join(str(v or "").split()).casefold()


def build(year: int) -> dict:
    b = data.bounds()
    if not b["sales_max"]:
        raise ValueError("В базе нет продаж")
    first = max(C.FIRST_YEAR, b["sales_min"].year)
    if not first <= year <= b["sales_max"].year:
        raise ValueError(f"Нет данных за {year} год")
    end = min(date(year, 12, 31), b["sales_max"])
    years = list(range(first, year + 1))
    ctx = metrics.Ctx(year=year, end=end, years=years, cash_min=b["cash_min"], cash_max=b["cash_max"])

    load_from = date(max(b["sales_min"].year, min(first, year - 1)), 1, 1)
    sales = data.sales(load_from, end)
    cash = data.cash(load_from, min(end, b["cash_max"]) if b["cash_max"] else end)
    # Подразделения кассы приводим к названиям из справочника продаж
    names = {_norm(s): s for s in sales["store"].unique()}
    cash["store"] = cash["store"].map(lambda s: names.get(_norm(s), s))
    cash = cash.groupby(["y", "m", "store"], as_index=False)[["cash_in", "cash_ret", "designer"]].sum()
    return metrics.build(sales, cash, ctx)


def build_pdf(year: int) -> bytes:
    return render.render_pdf(build(year))
