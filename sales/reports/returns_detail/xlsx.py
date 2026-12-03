# sales/reports/returns_detail/xlsx.py
"""Excel: детализация возвратов за период по подразделениям."""
from __future__ import annotations

from datetime import date, datetime
from io import BytesIO

import pandas as pd

from .data import NO_STORE


def _rng(d1: date, d2: date) -> str:
    return f"{d1:%d.%m.%Y}" if d1 == d2 else f"{d1:%d.%m.%Y} — {d2:%d.%m.%Y}"


def build_returns_excel(money: pd.DataFrame, goods: pd.DataFrame, d1: date, d2: date,
                        store: str | None = None) -> bytes:
    from openpyxl import Workbook
    from openpyxl.utils import get_column_letter
    from openpyxl.utils.dataframe import dataframe_to_rows

    from openpyxl.styles import Alignment, Border

    from sales.reports.xl_brand import (
        FMT_DATE, FMT_MONEY, FMT_QTY, NAVY, NAVY_3, TOTAL_ROW, build_toc, fill, finalize, font,
        set_number_format, side, style_table_sheet,
    )

    period = _rng(d1, d2)
    scope = f"подразделение «{store}»" if store else "все подразделения"
    stamp = f"{period} · {scope} · сформировано {datetime.now():%d.%m.%Y %H:%M}"
    wb = Workbook()
    wb.remove(wb.active)

    def write(ws, df):
        for row in dataframe_to_rows(df, index=False, header=True):
            ws.append([None if (isinstance(v, float) and v != v) else v for v in row])

    def widths(ws, values):
        for i, w in enumerate(values, start=1):
            ws.column_dimensions[get_column_letter(i)].width = w

    def date_format(ws, hdr, title="Дата"):
        for cc in range(1, ws.max_column + 1):
            if ws.cell(row=hdr, column=cc).value == title:
                for r in range(hdr + 1, ws.max_row + 1):
                    c = ws.cell(row=r, column=cc)
                    if c.value is not None:
                        c.number_format = FMT_DATE
                        c.alignment = Alignment(horizontal="left", vertical="center")

    def total_row(ws, hdr, label, sums: dict):
        """Строка «Итого» под таблицей; автофильтр её не захватывает."""
        r = ws.max_row + 1
        n = ws.max_column
        for cc in range(1, n + 1):
            head = ws.cell(row=hdr, column=cc).value
            v = label if cc == 1 else sums.get(head)
            c = ws.cell(row=r, column=cc, value=v)
            c.font = font(10, True, NAVY_3)
            c.fill = fill(TOTAL_ROW)
            c.border = Border(top=side(NAVY, "medium"), bottom=side(NAVY, "double"))
            if head in sums:
                c.number_format = FMT_QTY if "шт" in str(head) else FMT_MONEY
                c.alignment = Alignment(horizontal="right", vertical="center")

    # Сводка по подразделениям
    m = money.copy() if not money.empty else pd.DataFrame(columns=["store", "kind", "amount"])
    g = goods.copy() if not goods.empty else pd.DataFrame(columns=["store", "amount", "qty"])
    m["abs"] = m["amount"].abs() if len(m) else 0.0
    stores = sorted(set(m["store"]).union(set(g["store"])))
    rows = []
    for s in stores:
        ms, gs = m[m["store"] == s], g[g["store"] == s]
        rows.append({
            "Подразделение": s,
            "Возврат денег, ₽": float(ms["abs"].sum()),
            "в т.ч. розничные (касса), ₽": float(ms.loc[ms["kind"] == "Розничный возврат (касса)", "abs"].sum()),
            "в т.ч. возврат оплаты клиенту, ₽": float(ms.loc[ms["kind"] == "Возврат оплаты клиенту", "abs"].sum()),
            "Операций": int(len(ms)),
            "Возврат товара (продажи), ₽": float(gs["amount"].sum()),
            "Возврат товара, шт.": float(gs["qty"].sum()),
        })
    sm = pd.DataFrame(rows, columns=["Подразделение", "Возврат денег, ₽", "в т.ч. розничные (касса), ₽",
                                     "в т.ч. возврат оплаты клиенту, ₽", "Операций",
                                     "Возврат товара (продажи), ₽", "Возврат товара, шт."])
    if len(sm):
        tot = sm.sum(numeric_only=True)
        tot["Подразделение"] = "Итого"
        sm = pd.concat([sm, pd.DataFrame([tot])], ignore_index=True)
    ws = wb.create_sheet("Сводка")
    write(ws, sm)
    hdr = style_table_sheet(ws, title="ВОЗВРАТЫ ПО ПОДРАЗДЕЛЕНИЯМ", subtitle=stamp, freeze_col=2,
                            key_headers=("Возврат денег, ₽",), wrap_headers=[c for c in sm.columns][1:])
    set_number_format(ws, hdr, [c for c in sm.columns if c.endswith("₽")], FMT_MONEY)
    set_number_format(ws, hdr, ["Операций", "Возврат товара, шт."], FMT_QTY)
    widths(ws, [28, 16, 16, 18, 11, 18, 13])

    # Деньги: каждая операция
    cols = {"date": "Дата", "store": "Подразделение", "kind": "Вид возврата", "amount": "Сумма, ₽",
            "order_number": "Заказ", "client": "Клиент", "manager": "Менеджер", "register": "Документ 1С",
            "oper_type": "Тип операции", "cash_deck": "Касса / счёт", "doc_number": "Номер документа"}
    md = money.copy() if not money.empty else pd.DataFrame(columns=list(cols))
    if len(md):
        md["date"] = pd.to_datetime(md["date"]).dt.date
        md["amount"] = md["amount"].abs()
    ws = wb.create_sheet("Возвраты денег")
    write(ws, md.reindex(columns=list(cols)).rename(columns=cols))
    hdr = style_table_sheet(ws, title="ВОЗВРАТЫ ДЕНЕГ КЛИЕНТАМ",
                            subtitle=f"{len(md)} операций на {md['amount'].abs().sum():,.0f} ₽ · {stamp}"
                                     .replace(",", " "),
                            freeze_col=3, key_headers=("Сумма, ₽",))
    set_number_format(ws, hdr, ["Сумма, ₽"], FMT_MONEY)
    date_format(ws, hdr)
    if len(md):
        total_row(ws, hdr, "Итого", {"Сумма, ₽": float(md["amount"].sum())})
    widths(ws, [12, 24, 24, 14, 14, 30, 24, 44, 44, 22, 16])

    # Товар: возвраты в продажах
    gcols = {"date": "Дата", "store": "Подразделение", "order_number": "Заказ", "fullname": "Номенклатура",
             "article": "Артикул", "qty": "Кол-во, шт.", "amount": "Сумма возврата, ₽"}
    gd = goods.copy() if not goods.empty else pd.DataFrame(columns=list(gcols))
    if len(gd):
        gd["date"] = pd.to_datetime(gd["date"]).dt.date
    ws = wb.create_sheet("Возвраты товара")
    write(ws, gd.reindex(columns=list(gcols)).rename(columns=gcols))
    hdr = style_table_sheet(ws, title="ВОЗВРАТ ТОВАРА (ДАННЫЕ ПРОДАЖ)",
                            subtitle=f"{len(gd)} строк · это товар, а не деньги · {stamp}",
                            freeze_col=3, key_headers=("Сумма возврата, ₽",))
    set_number_format(ws, hdr, ["Сумма возврата, ₽"], FMT_MONEY)
    set_number_format(ws, hdr, ["Кол-во, шт."], FMT_QTY)
    date_format(ws, hdr)
    if len(gd):
        total_row(ws, hdr, "Итого", {"Кол-во, шт.": float(gd["qty"].sum()),
                                                      "Сумма возврата, ₽": float(gd["amount"].sum())})
    widths(ws, [12, 24, 16, 50, 16, 11, 16])

    total_money = float(m["abs"].sum()) if len(m) else 0.0
    no_store = float(m.loc[m["store"] == NO_STORE, "abs"].sum()) if len(m) else 0.0
    build_toc(
        wb,
        title="Возвраты",
        subtitle=f"{period} · {scope}",
        params="«Возврат денег» — как в газете и ДДС: операции 1С «Возврат оплаты клиенту» и «Отчёт о розничных "
               "возвратах» (касса) по дате операции. «Возврат товара» — по данным продаж, это не деньги: "
               "товар могут вернуть, а деньги зачесть в другой заказ или вернуть другим днём.",
        sheets=[("Сводка", "Деньги и товар по каждому подразделению"),
                ("Возвраты денег", "Каждая операция: дата, документ 1С, касса, заказ, клиент, сумма"),
                ("Возвраты товара", "Каждая строка возврата товара из продаж")],
        cards=[
            ("ВОЗВРАТ ДЕНЕГ, ₽", total_money, FMT_MONEY, f"{len(m)} операций"),
            ("ВОЗВРАТ ТОВАРА, ₽", float(g["amount"].sum()) if len(g) else 0.0, FMT_MONEY, "по данным продаж"),
            ("БЕЗ ПОДРАЗДЕЛЕНИЯ, ₽", no_store, FMT_MONEY, "не попадают в газету"),
            ("ПОДРАЗДЕЛЕНИЙ", len(stores), FMT_QTY, scope),
        ],
    )
    finalize(wb, ["Оглавление", "Сводка", "Возвраты денег", "Возвраты товара"])
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
