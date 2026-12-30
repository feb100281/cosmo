# sales/reports/hub/views.py
"""Раздел «Отчёты»: список отчётов и формы выгрузки за период."""
from __future__ import annotations

from datetime import date, timedelta
from urllib.parse import quote

from django.contrib import admin
from django.shortcuts import render
from django.urls import reverse

from sales.reports.meeting_brief.periods import presets

MAX_DAYS = 366

REPORTS = [
    {
        "title": "Отчёт к совещанию",
        "text": "Деньги и план, заказы по менеджерам и подразделениям, контроль заказов, остатки. "
                "PDF, Excel с задачами менеджерам и Excel по заказам.",
        "url_name": "meeting_brief",
        "icon": "fa-solid fa-people-group",
    },
    {
        "title": "Продажи по SKU",
        "text": "Excel: продажи и возвраты по номенклатуре и штрихкодам, с разбивкой по категориям "
                "и производителям. Любой период, в том числе один день.",
        "url_name": "reports_sku",
        "icon": "fa-solid fa-barcode",
    },
    {
        "title": "Возвраты",
        "text": "Excel: каждая операция возврата денег и возврат товара по данным продаж. "
                "Любой период, всё или одно подразделение.",
        "url_name": "reports_returns",
        "icon": "fa-solid fa-rotate-left",
    },
    {
        "title": "Поступления (кэш)",
        "text": "Excel: поступления денег по подразделениям, по дням и каждая операция; "
                "отдельно оплаты по заказам другого подразделения. Любой период и подразделение.",
        "url_name": "reports_cash",
        "icon": "fa-solid fa-sack-dollar",
    },
    {
        "title": "Дизайнеры в продажах",
        "text": "Excel: какую долю оборота и заказов дают дизайнеры (агенты) — по подразделениям, менеджерам "
                "и каждому дизайнеру. Любой период.",
        "url_name": "reports_agents",
        "icon": "fa-solid fa-pen-ruler",
    },
    {
        "title": "Годовой отчёт",
        "text": "PDF: итоги года по сети и подразделениям — отгрузки, поступления денег, средний чек, возвраты, "
                "выплаты дизайнерам, менеджеры и категории. Сравнение с прошлым годом и динамика по годам.",
        "url_name": "reports_annual",
        "icon": "fa-solid fa-book",
    },
]


def _presets() -> list[dict]:
    today = date.today()
    yesterday = today - timedelta(days=1)
    items = [("Вчера", yesterday, yesterday)] + presets(today)
    return [{"name": n, "start": a.isoformat(), "end": b.isoformat()} for n, a, b in items]


def hub_view(request):
    reports = [{**r, "url": reverse(r["url_name"])} for r in REPORTS]
    context = {**admin.site.each_context(request), "title": "Отчёты", "reports": reports}
    return render(request, "admin/reports/hub.html", context)


def sku_view(request):
    yesterday = date.today() - timedelta(days=1)
    error = ""
    start_s = request.GET.get("start") or yesterday.isoformat()
    end_s = request.GET.get("end") or start_s

    if request.GET.get("download"):
        try:
            start, end = date.fromisoformat(start_s), date.fromisoformat(end_s)
        except ValueError:
            error = "Укажите даты начала и конца периода"
        else:
            if start > end:
                error = "Дата начала позже даты окончания"
            elif (end - start).days + 1 > MAX_DAYS:
                error = f"Период не может быть длиннее {MAX_DAYS} дней"
            else:
                from sales.reports.sku_breakdown.exporter import build_sku_breakdown_period_response

                return build_sku_breakdown_period_response(start, end)

    context = {
        **admin.site.each_context(request),
        "title": "Продажи по SKU",
        "start": start_s,
        "end": end_s,
        "presets": _presets(),
        "error": error,
        "hub_url": reverse("reports_hub"),
    }
    return render(request, "admin/reports/sku.html", context)


def returns_view(request):
    """Детализация возвратов за период и подразделение."""
    from sales.reports.returns_detail.data import goods_returns, money_returns, store_names

    yesterday = date.today() - timedelta(days=1)
    error = ""
    start_s = request.GET.get("start") or yesterday.replace(day=1).isoformat()
    end_s = request.GET.get("end") or yesterday.isoformat()
    store = request.GET.get("store", "")

    if request.GET.get("download"):
        try:
            start, end = date.fromisoformat(start_s), date.fromisoformat(end_s)
        except ValueError:
            error = "Укажите даты начала и конца периода"
        else:
            if start > end:
                error = "Дата начала позже даты окончания"
            elif (end - start).days + 1 > MAX_DAYS:
                error = f"Период не может быть длиннее {MAX_DAYS} дней"
            else:
                from django.http import HttpResponse

                from sales.reports.returns_detail.xlsx import build_returns_excel

                data = build_returns_excel(money_returns(start, end, store or None),
                                           goods_returns(start, end, store or None), start, end, store or None)
                name = f"Returns_{start:%Y%m%d}_{end:%Y%m%d}.xlsx"
                resp = HttpResponse(
                    data, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
                resp["Content-Disposition"] = f'attachment; filename="{name}"'
                resp["Cache-Control"] = "no-store"
                return resp

    context = {
        **admin.site.each_context(request),
        "title": "Возвраты",
        "start": start_s,
        "end": end_s,
        "store": store,
        "stores": store_names(),
        "presets": _presets(),
        "error": error,
        "hub_url": reverse("reports_hub"),
    }
    return render(request, "admin/reports/returns.html", context)


def agents_view(request):
    """Доля дизайнеров (агентов) в продажах за период."""
    yesterday = date.today() - timedelta(days=1)
    error = ""
    start_s = request.GET.get("start") or yesterday.replace(day=1).isoformat()
    end_s = request.GET.get("end") or yesterday.isoformat()

    if request.GET.get("download"):
        try:
            start, end = date.fromisoformat(start_s), date.fromisoformat(end_s)
        except ValueError:
            error = "Укажите даты начала и конца периода"
        else:
            if start > end:
                error = "Дата начала позже даты окончания"
            elif (end - start).days + 1 > MAX_DAYS:
                error = f"Период не может быть длиннее {MAX_DAYS} дней"
            else:
                from django.http import HttpResponse

                from sales.reports.agents_share.report import build_excel, load
                from sales.reports.sku_breakdown.exporter import compare_range

                p1, p2 = compare_range(start, end)
                resp = HttpResponse(
                    build_excel(load(start, end), start, end, load(p1, p2), p1, p2),
                    content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
                resp["Content-Disposition"] = f'attachment; filename="Designers_{start:%Y%m%d}_{end:%Y%m%d}.xlsx"'
                resp["Cache-Control"] = "no-store"
                return resp

    context = {
        **admin.site.each_context(request),
        "title": "Дизайнеры в продажах",
        "start": start_s,
        "end": end_s,
        "presets": _presets(),
        "error": error,
        "hub_url": reverse("reports_hub"),
    }
    return render(request, "admin/reports/agents.html", context)


def cash_view(request):
    """Детализация поступлений за период и подразделение."""
    from sales.reports.cash_detail.data import cash_in, store_names

    yesterday = date.today() - timedelta(days=1)
    error = ""
    start_s = request.GET.get("start") or yesterday.replace(day=1).isoformat()
    end_s = request.GET.get("end") or yesterday.isoformat()
    store = request.GET.get("store", "")

    if request.GET.get("download"):
        try:
            start, end = date.fromisoformat(start_s), date.fromisoformat(end_s)
        except ValueError:
            error = "Укажите даты начала и конца периода"
        else:
            if start > end:
                error = "Дата начала позже даты окончания"
            elif (end - start).days + 1 > MAX_DAYS:
                error = f"Период не может быть длиннее {MAX_DAYS} дней"
            else:
                from django.http import HttpResponse

                from sales.reports.cash_detail.xlsx import build_cash_excel

                resp = HttpResponse(
                    build_cash_excel(cash_in(start, end, store or None), start, end, store or None),
                    content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
                resp["Content-Disposition"] = f'attachment; filename="Cash_{start:%Y%m%d}_{end:%Y%m%d}.xlsx"'
                resp["Cache-Control"] = "no-store"
                return resp

    context = {
        **admin.site.each_context(request),
        "title": "Поступления (кэш)",
        "start": start_s,
        "end": end_s,
        "store": store,
        "stores": store_names(),
        "presets": _presets(),
        "error": error,
        "hub_url": reverse("reports_hub"),
    }
    return render(request, "admin/reports/cash.html", context)


def annual_view(request):
    """Годовой отчёт (PDF): год против прошлого и динамика по годам."""
    from sales.reports.annual.data import available_years

    error = ""
    years = available_years()
    year_s = request.GET.get("year") or (str(years[0]) if years else "")

    if request.GET.get("download"):
        try:
            year = int("".join(ch for ch in year_s if ch.isdigit()))
        except ValueError:
            error = "Выберите год"
        else:
            from django.http import HttpResponse

            from sales.reports.annual import config as annual_config
            from sales.reports.annual.report import build_pdf

            try:
                pdf = build_pdf(year)
            except ValueError as exc:
                error = str(exc)
            else:
                resp = HttpResponse(pdf, content_type="application/pdf")
                name = annual_config.PDF_FILENAME.format(year=year)
                resp["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(name)}"
                resp["Cache-Control"] = "no-store"
                return resp

    context = {
        **admin.site.each_context(request),
        "title": "Годовой отчёт",
        "years": years,
        "year": year_s,
        "error": error,
        "hub_url": reverse("reports_hub"),
    }
    return render(request, "admin/reports/annual.html", context)
