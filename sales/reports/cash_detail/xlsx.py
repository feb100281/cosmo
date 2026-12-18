# sales/reports/cash_detail/xlsx.py
"""Excel: поступления денег за период — сводка, по дням, каждая операция, расхождения подразделений."""
from __future__ import annotations

from datetime import date, datetime
from io import BytesIO

import pandas as pd


def build_cash_excel(df: pd.DataFrame, d1: date, d2: date, store: str | None = None) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border
    from openpyxl.utils import get_column_letter
    from openpyxl.utils.dataframe import dataframe_to_rows

    from sales.reports.xl_brand import (
        EXPENSE, FMT_DATE, FMT_MONEY, FMT_QTY, NAVY, NAVY_3, TOTAL_ROW, build_toc, fill, finalize, font,
        set_number_format, side, style_table_sheet,
    )

    period = f"{d1:%d.%m.%Y}" if d1 == d2 else f"{d1:%d.%m.%Y} — {d2:%d.%m.%Y}"
    scope = f"подразделение «{store}»" if store else "все подразделения"
    stamp = f"{period} · {scope} · сформировано {datetime.now():%d.%m.%Y %H:%M}"
    df = df.copy() if not df.empty else pd.DataFrame(
        columns=["date", "store", "kind", "amount", "order_number", "client", "manager", "order_store",
                 "register", "oper_type", "cash_deck", "doc_number", "mismatch"])
    if len(df):
        df["date"] = pd.to_datetime(df["date"]).dt.date
    wb = Workbook()
    wb.remove(wb.active)

    def write(ws, t):
        for row in dataframe_to_rows(t, index=False, header=True):
            ws.append([None if (isinstance(v, float) and v != v) else v for v in row])

    def widths(ws, values):
        for i, w in enumerate(values, start=1):
            ws.column_dimensions[get_column_letter(i)].width = w

    def dates(ws, hdr, title="Дата"):
        for cc in range(1, ws.max_column + 1):
            if ws.cell(row=hdr, column=cc).value == title:
                for r in range(hdr + 1, ws.max_row + 1):
                    c = ws.cell(row=r, column=cc)
                    if c.value is not None:
                        c.number_format = FMT_DATE
                        c.alignment = Alignment(horizontal="left")

    def total_row(ws, hdr, sums: dict, label="Итого"):
        r = ws.max_row + 1
        for cc in range(1, ws.max_column + 1):
            head = ws.cell(row=hdr, column=cc).value
            v = label if cc == 1 else sums.get(head)
            c = ws.cell(row=r, column=cc, value=v)
            c.font = font(10, True, NAVY_3)
            c.fill = fill(TOTAL_ROW)
            c.border = Border(top=side(NAVY, "medium"), bottom=side(NAVY, "double"))
            if head in sums:
                c.number_format = FMT_QTY if head == "Операций" else FMT_MONEY
                c.alignment = Alignment(horizontal="right")

    # Сводка по подразделениям (по подразделению операции)
    rows = []
    for s, g in df.groupby("store"):
        rows.append({
            "Подразделение (по ДДС)": s,
            "Поступления, ₽": g["amount"].sum(),
            "Розница (касса), ₽": g.loc[g["kind"] == "Розница (касса)", "amount"].sum(),
            "Оплаты от клиентов, ₽": g.loc[g["kind"] == "Оплата от клиента", "amount"].sum(),
            "в т.ч. по заказам другого подразделения, ₽": g.loc[g["mismatch"], "amount"].sum(),
            "Операций": len(g),
        })
    sm = pd.DataFrame(rows, columns=["Подразделение (по ДДС)", "Поступления, ₽", "Розница (касса), ₽",
                                     "Оплаты от клиентов, ₽", "в т.ч. по заказам другого подразделения, ₽",
                                     "Операций"])
    sm = sm.sort_values("Поступления, ₽", ascending=False)
    ws = wb.create_sheet("Сводка")
    write(ws, sm)
    hdr = style_table_sheet(ws, title="ПОСТУПЛЕНИЯ ПО ПОДРАЗДЕЛЕНИЯМ", subtitle=stamp, freeze_col=2,
                            key_headers=("Поступления, ₽",), wrap_headers=list(sm.columns)[1:])
    set_number_format(ws, hdr, [c for c in sm.columns if c.endswith("₽")], FMT_MONEY)
    set_number_format(ws, hdr, ["Операций"], FMT_QTY)
    if len(sm):
        total_row(ws, hdr, {c: sm[c].sum() for c in sm.columns[1:]})
    ws.row_dimensions[hdr].height = 44
    widths(ws, [30, 16, 16, 16, 20, 11])

    # По дням: строки — даты, колонки — подразделения
    ws = wb.create_sheet("По дням")
    if len(df):
        pv = df.pivot_table(index="date", columns="store", values="amount", aggfunc="sum", fill_value=0.0)
        pv = pv[pv.sum().sort_values(ascending=False).index]
        pv["Итого за день"] = pv.sum(axis=1)
        pv = pv.reset_index().rename(columns={"date": "Дата"})
    else:
        pv = pd.DataFrame(columns=["Дата"])
    write(ws, pv)
    hdr = style_table_sheet(ws, title="ПОСТУПЛЕНИЯ ПО ДНЯМ", subtitle=f"для сверки с ДДС по дням · {stamp}",
                            freeze_col=2, key_headers=("Итого за день",), wrap_headers=list(pv.columns)[1:])
    set_number_format(ws, hdr, list(pv.columns)[1:], FMT_MONEY)
    dates(ws, hdr)
    if len(pv):
        total_row(ws, hdr, {c: pv[c].sum() for c in pv.columns[1:]})
    ws.row_dimensions[hdr].height = 44
    widths(ws, [12] + [15] * (len(pv.columns) - 1))

    # Операции
    cols = {"date": "Дата", "store": "Подразделение (по ДДС)", "order_store": "Подразделение заказа",
            "kind": "Вид", "amount": "Сумма, ₽", "order_number": "Заказ", "client": "Клиент", "manager": "Менеджер",
            "register": "Документ 1С", "cash_deck": "Касса / счёт", "doc_number": "Номер документа"}
    ops = df.reindex(columns=list(cols) + ["mismatch"])
    ws = wb.create_sheet("Операции")
    write(ws, ops[list(cols)].rename(columns=cols))
    hdr = style_table_sheet(ws, title="ПОСТУПЛЕНИЯ: КАЖДАЯ ОПЕРАЦИЯ",
                            subtitle=f"{len(ops)} операций · красным — подразделение заказа не совпадает с ДДС · "
                                     f"{stamp}", freeze_col=3, key_headers=("Сумма, ₽",),
                            wrap_headers=("Подразделение (по ДДС)", "Подразделение заказа"))
    set_number_format(ws, hdr, ["Сумма, ₽"], FMT_MONEY)
    dates(ws, hdr)
    for i, bad in enumerate(ops["mismatch"].fillna(False).tolist(), start=hdr + 1):
        if bad:
            for cc in (2, 3):
                ws.cell(row=i, column=cc).font = font(10, True, EXPENSE)
    if len(ops):
        total_row(ws, hdr, {"Сумма, ₽": ops["amount"].sum()})
    widths(ws, [12, 24, 24, 18, 14, 14, 30, 24, 44, 22, 16])

    # Расхождения подразделений
    mm = df[df["mismatch"]]
    ws = wb.create_sheet("Другое подразделение")
    write(ws, mm.reindex(columns=list(cols)).rename(columns=cols))
    hdr = style_table_sheet(ws, title="ОПЛАТЫ ПО ЗАКАЗАМ ДРУГОГО ПОДРАЗДЕЛЕНИЯ",
                            subtitle=f"Операций: {len(mm)}, сумма {mm['amount'].sum():,.0f} ₽".replace(",", " ")
                                     + ". В ДДС оплата учтена в одном подразделении, а заказ сейчас числится в другом "
                                     f"(например, после переноса заказа) · {stamp}",
                            freeze_col=3, key_headers=("Сумма, ₽",),
                            wrap_headers=("Подразделение (по ДДС)", "Подразделение заказа"))
    set_number_format(ws, hdr, ["Сумма, ₽"], FMT_MONEY)
    dates(ws, hdr)
    if len(mm):
        total_row(ws, hdr, {"Сумма, ₽": mm["amount"].sum()})
    widths(ws, [12, 24, 24, 18, 14, 14, 30, 24, 44, 22, 16])

    build_toc(
        wb, title="Поступления (кэш)", subtitle=f"{period} · {scope}",
        params="Операции 1С «Поступление оплаты от клиента» и «Отчёт о розничных "
               "продажах», по дате операции и подразделению операции (как в ДДС). Если выбрано подразделение, "
               "в файл попадают и оплаты по его заказам, учтённые в других подразделениях.",
        sheets=[("Сводка", "Поступления по подразделениям: розница и оплаты от клиентов"),
                ("По дням", "Дата × подразделение — для сверки с ДДС"),
                ("Операции", "Каждая операция: документ 1С, касса, заказ, клиент, подразделение заказа"),
                ("Другое подразделение", "Оплаты, где подразделение в ДДС и у заказа не совпадают")],
        cards=[("ПОСТУПЛЕНИЯ, ₽", float(df["amount"].sum()) if len(df) else 0.0, FMT_MONEY, f"{len(df)} операций"),
               ("РОЗНИЦА (КАССА), ₽", float(df.loc[df["kind"] == "Розница (касса)", "amount"].sum()) if len(df) else 0.0,
                FMT_MONEY, "отчёты о розничных продажах"),
               ("ДРУГОЕ ПОДРАЗДЕЛЕНИЕ, ₽", float(mm["amount"].sum()) if len(mm) else 0.0, FMT_MONEY,
                f"{len(mm)} операций"),
               ("ПОДРАЗДЕЛЕНИЙ", int(df["store"].nunique()) if len(df) else 0, FMT_QTY, scope)],
    )
    finalize(wb, ["Оглавление", "Сводка", "По дням", "Операции", "Другое подразделение"])
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
