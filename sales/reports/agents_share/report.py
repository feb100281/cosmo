# sales/reports/agents_share/report.py
"""Дизайнеры (агенты) в продажах: доля оборота и заказов, показатели, сравнение, графики, детализация."""
from __future__ import annotations

from datetime import date, datetime
from io import BytesIO

import pandas as pd
from django.db import connection

NO_STORE = "Без подразделения"
NO_MANAGER = "Без менеджера"
NO_CAT = "Без категории"
TOP_N = 10


# ---------------------------------------------------------------- данные

def load(d1: date, d2: date) -> pd.DataFrame:
    """Продажи за период: месяц, подразделение, менеджер, агент, заказ, категория; суммы."""
    with connection.cursor() as cur:
        cur.execute(
            """
            SELECT DATE_FORMAT(s.date, '%%Y-%%m') AS month,
                   COALESCE(st.name, %s) AS store,
                   COALESCE(m.report_name, m.name, %s) AS manager,
                   COALESCE(a.report_name, a.name) AS agent,
                   NULLIF(TRIM(s.client_order_number), '') AS order_no,
                   COALESCE(r.name, c.name, %s) AS root_cat,
                   COALESCE(c.name, %s) AS cat,
                   SUM(s.dt) AS dt, SUM(s.cr) AS cr
            FROM sales_salesdata s
            LEFT JOIN corporate_stores st ON st.id = s.store_id
            LEFT JOIN corporate_managers m ON m.id = s.manager_id
            LEFT JOIN corporate_agents a ON a.id = s.agent_id
            LEFT JOIN corporate_items i ON i.id = s.item_id
            LEFT JOIN corporate_cattree c ON c.id = i.cat_id
            LEFT JOIN corporate_cattree r ON r.tree_id = c.tree_id AND r.level = 0
            WHERE s.date BETWEEN %s AND %s
            GROUP BY month, store, manager, agent, order_no, root_cat, cat
            """,
            [NO_STORE, NO_MANAGER, NO_CAT, NO_CAT, d1, d2],
        )
        cols = [c[0] for c in cur.description]
        df = pd.DataFrame(cur.fetchall(), columns=cols)
    return prepare(df)


def prepare(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        df = pd.DataFrame(columns=["month", "store", "manager", "agent", "order_no", "root_cat", "cat", "dt", "cr"])
    for c in ("dt", "cr"):
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0.0)
    df["net"] = df["dt"] - df["cr"]
    df["is_agent"] = df["agent"].notna() & (df["agent"].astype(str).str.strip() != "")
    return df


def _share(a: float, b: float) -> float:
    return float(a) / float(b) if b else 0.0


def metrics(df: pd.DataFrame) -> dict:
    """Ключевые показатели по всей сети."""
    ag, other = df[df["is_agent"]], df[~df["is_agent"]]
    orders = df["order_no"].dropna().nunique()
    orders_ag = ag["order_no"].dropna().nunique()
    orders_other = other["order_no"].dropna().nunique()
    by_agent = ag.groupby("agent")["net"].sum().sort_values(ascending=False)
    n_ag = int(by_agent.size)
    return {
        "net": df["net"].sum(), "net_ag": ag["net"].sum(), "share_net": _share(ag["net"].sum(), df["net"].sum()),
        "orders": orders, "orders_ag": orders_ag, "share_orders": _share(orders_ag, orders),
        "avg_ag": _share(ag["net"].sum(), orders_ag),
        "avg_other": _share(other.loc[other["order_no"].notna(), "net"].sum(), orders_other),
        "agents": n_ag, "net_per_agent": _share(ag["net"].sum(), n_ag), "orders_per_agent": _share(orders_ag, n_ag),
        "top_share": _share(by_agent.head(TOP_N).sum(), by_agent.sum()),
        "ret_ag": _share(ag["cr"].sum(), ag["dt"].sum()), "ret_other": _share(other["cr"].sum(), other["dt"].sum()),
        "stores_ag": int(ag["store"].nunique()),
    }


def by(df: pd.DataFrame, col: str) -> pd.DataFrame:
    rows = []
    for key, g in df.groupby(col, dropna=False):
        ag = g[g["is_agent"]]
        rows.append({col: key, "net": g["net"].sum(), "net_ag": ag["net"].sum(),
                     "orders": g["order_no"].dropna().nunique(), "orders_ag": ag["order_no"].dropna().nunique(),
                     "agents": ag["agent"].nunique()})
    t = pd.DataFrame(rows, columns=[col, "net", "net_ag", "orders", "orders_ag", "agents"])
    t["share_net"] = [_share(a, b) for a, b in zip(t["net_ag"], t["net"])]
    t["share_orders"] = [_share(a, b) for a, b in zip(t["orders_ag"], t["orders"])]
    t["avg_ag"] = [_share(a, b) for a, b in zip(t["net_ag"], t["orders_ag"])]
    total_ag = t["net_ag"].sum()
    t["part_ag"] = [_share(a, total_ag) for a in t["net_ag"]]
    return t.sort_values("net_ag", ascending=False).reset_index(drop=True)


def agents_table(df: pd.DataFrame, prev: pd.DataFrame) -> pd.DataFrame:
    ag = df[df["is_agent"]]
    if ag.empty:
        return pd.DataFrame()
    total = ag["net"].sum()
    prev_net = prev[prev["is_agent"]].groupby("agent")["net"].sum() if len(prev) else pd.Series(dtype=float)
    rows = []
    for name, g in ag.groupby("agent"):
        st = g.groupby("store")["net"].sum().sort_values(ascending=False)
        mg = g.groupby("manager")["net"].sum().sort_values(ascending=False)
        ct = g.groupby("root_cat")["net"].sum().sort_values(ascending=False)
        orders = g["order_no"].dropna().nunique()
        p = float(prev_net.get(name, 0.0))
        rows.append({
            "agent": name, "net": g["net"].sum(), "share": _share(g["net"].sum(), total), "orders": orders,
            "avg": _share(g["net"].sum(), orders), "prev": p, "diff": g["net"].sum() - p,
            "status": "новый" if p == 0 else "",
            "main_store": st.index[0], "stores_n": int(st.size), "manager": mg.index[0],
            "main_cat": ct.index[0], "ret": _share(g["cr"].sum(), g["dt"].sum()),
        })
    t = pd.DataFrame(rows).sort_values("net", ascending=False).reset_index(drop=True)
    t.insert(0, "rank", range(1, len(t) + 1))
    return t


# ---------------------------------------------------------------- Excel

def build_excel(df: pd.DataFrame, d1: date, d2: date, prev: pd.DataFrame | None = None,
                p1: date | None = None, p2: date | None = None) -> bytes:
    from openpyxl import Workbook
    from openpyxl.chart import BarChart, LineChart, Reference
    from openpyxl.styles import Alignment, Border
    from openpyxl.utils import get_column_letter
    from openpyxl.utils.dataframe import dataframe_to_rows

    from sales.reports.xl_brand import (
        EXPENSE, FMT_MONEY, FMT_QTY, FMT_SHARE, MUTED, NAVY, NAVY_3, SURFACE_4, TEXT_2, TOTAL_ROW, build_toc,
        fill, finalize, font, set_number_format, side, style_table_sheet,
    )

    if "is_agent" not in df.columns:
        df = prepare(df.copy())
    prev = prepare(prev.copy()) if prev is not None and len(prev) else prepare(pd.DataFrame())
    rng = lambda a, b: f"{a:%d.%m.%Y}" if a == b else f"{a:%d.%m.%Y} — {b:%d.%m.%Y}"
    period = rng(d1, d2)
    prev_l = rng(p1, p2) if p1 else ""
    stamp = f"{period} · продажи за вычетом возвратов · сформировано {datetime.now():%d.%m.%Y %H:%M}"
    POS = "2E7D5B"
    wb = Workbook()
    wb.remove(wb.active)

    def money(v):
        a = abs(v)
        if a >= 1e6:
            return f"{v / 1e6:.1f}".replace(".", ",") + " млн ₽"
        return f"{v / 1e3:.0f} тыс. ₽" if a >= 1e3 else f"{v:.0f} ₽"

    pct = lambda v: f"{v * 100:.0f}%"

    def write(ws, t: pd.DataFrame, cols: dict):
        out = t.reindex(columns=list(cols)).rename(columns=cols)
        for row in dataframe_to_rows(out, index=False, header=True):
            ws.append([None if (isinstance(v, float) and v != v) else v for v in row])

    def widths(ws, values):
        for i, w in enumerate(values, start=1):
            ws.column_dimensions[get_column_letter(i)].width = w

    def total_row(ws, hdr, values: dict, formats: dict):
        r = ws.max_row + 1
        for cc in range(1, ws.max_column + 1):
            head = ws.cell(row=hdr, column=cc).value
            v = "Итого" if cc == 1 else values.get(head)
            c = ws.cell(row=r, column=cc, value=v)
            c.font = font(10, True, NAVY_3)
            c.fill = fill(TOTAL_ROW)
            c.border = Border(top=side(NAVY, "medium"), bottom=side(NAVY, "double"))
            if head in formats and v is not None:
                c.number_format = formats[head]
                c.alignment = Alignment(horizontal="right", vertical="center")

    cur, was = metrics(df), metrics(prev) if len(prev) else None
    has_prev = was is not None and was["net"] != 0

    # --- Показатели
    ws = wb.create_sheet("Показатели")
    ws.append(["Показатель", f"{period}", f"{prev_l}" if has_prev else "Период сравнения", "Изменение", "Что это"])
    spec = [
        ("Продажи всего, ₽", "net", "money", "Оборот всех подразделений"),
        ("Через дизайнеров, ₽", "net_ag", "money", "Продажи с заполненным полем «Агент»"),
        ("Доля дизайнеров в обороте", "share_net", "share", "Через дизайнеров / продажи всего"),
        ("Заказов всего", "orders", "qty", "Уникальные номера заказов клиента"),
        ("Заказов с дизайнером", "orders_ag", "qty", ""),
        ("Доля заказов дизайнеров", "share_orders", "share", ""),
        ("Средний заказ дизайнера, ₽", "avg_ag", "money", "Оборот дизайнеров / их заказы"),
        ("Средний заказ без дизайнера, ₽", "avg_other", "money", "Для сравнения: заказы без агента"),
        ("Дизайнеров с продажами", "agents", "qty", ""),
        ("Оборот на одного дизайнера, ₽", "net_per_agent", "money", ""),
        ("Заказов на одного дизайнера", "orders_per_agent", "dec", ""),
        (f"Доля топ-{TOP_N} дизайнеров", "top_share", "share", "Насколько оборот зависит от нескольких дизайнеров"),
        ("Возвраты у дизайнеров, % продаж", "ret_ag", "share", ""),
        ("Возвраты без дизайнера, % продаж", "ret_other", "share", ""),
        ("Подразделений, где работали дизайнеры", "stores_ag", "qty", ""),
    ]
    fmt = {"money": FMT_MONEY, "qty": FMT_QTY, "share": FMT_SHARE, "dec": "0.0"}
    for title, key, kind, note in spec:
        a = cur[key]
        b = was[key] if has_prev else None
        if b is None:
            ch = None
        elif kind == "share":
            ch = (a - b) * 100
        else:
            ch = _share(a - b, b) if b else None
        ws.append([title, a, b, ch, note])
    hdr = style_table_sheet(ws, title="ДИЗАЙНЕРЫ В ПРОДАЖАХ: ПОКАЗАТЕЛИ",
                            subtitle=f"{stamp}" + (f" · сравнение с {prev_l}" if has_prev else ""),
                            freeze_col=2, key_headers=(period,))
    for i, (_t, _k, kind, _n) in enumerate(spec, start=hdr + 1):
        for col in (2, 3):
            ws.cell(row=i, column=col).number_format = fmt[kind]
            ws.cell(row=i, column=col).alignment = Alignment(horizontal="right")
        c = ws.cell(row=i, column=4)
        c.number_format = '+0.0" п.п.";-0.0" п.п.";"0"' if kind == "share" else '+0%;-0%;0%'
        c.alignment = Alignment(horizontal="right")
        if c.value:
            good = c.value > 0 if not _k.startswith("ret") else c.value < 0
            c.font = font(10, True, POS if good else EXPENSE)
        ws.cell(row=i, column=5).font = font(9, color=MUTED)
    widths(ws, [40, 18, 18, 13, 52])

    # --- Выводы
    st = by(df, "store")
    ws = wb.create_sheet("Выводы")
    ws.column_dimensions["A"].width = 3
    ws.column_dimensions["B"].width = 110
    L = [("h1", "Дизайнеры (агенты) в продажах"), ("sub", stamp + (f" · сравнение с {prev_l}" if has_prev else ""))]
    if cur["net"]:
        ch = ""
        if has_prev:
            d = (cur["share_net"] - was["share_net"]) * 100
            ch = f" (было {pct(was['share_net'])}, {'+' if d >= 0 else '−'}{abs(d):.1f} п.п.)".replace(".", ",", 1)
        L += [
            ("h2", "Главное"),
            ("p", f"Через дизайнеров прошло {money(cur['net_ag'])} из {money(cur['net'])} — "
                  f"{pct(cur['share_net'])} оборота{ch}."),
            ("p", f"Заказов с дизайнером {cur['orders_ag']} из {cur['orders']} — {pct(cur['share_orders'])}. "
                  f"Средний заказ дизайнера {money(cur['avg_ag'])} против {money(cur['avg_other'])} без дизайнера"
                  + (f" — в {cur['avg_ag'] / cur['avg_other']:.1f} раза больше".replace(".", ",")
                     if cur["avg_other"] and cur["avg_ag"] > cur["avg_other"] else "") + "."),
            ("p", f"Работали дизайнеров: {cur['agents']}, в среднем {money(cur['net_per_agent'])} и "
                  f"{cur['orders_per_agent']:.1f} заказа на каждого. ".replace(".", ",", 1)
                  + f"Топ-{TOP_N} дают {pct(cur['top_share'])} оборота дизайнеров."),
        ]
        if cur["ret_ag"] or cur["ret_other"]:
            L.append(("p", f"Возвраты: у дизайнеров {cur['ret_ag'] * 100:.1f}% продаж, "
                           f"без дизайнера {cur['ret_other'] * 100:.1f}%.".replace(".", ",", 2)))
        dz = st[st["store"].str.contains("изайн", case=False, na=False)]
        L.append(("h2", "Где оформляют заказы дизайнеров"))
        if len(dz) and cur["net_ag"]:
            out = cur["net_ag"] - dz["net_ag"].sum()
            L.append(("p", f"Вне подразделения «{dz.iloc[0]['store']}» оформлено {money(out)} — "
                           f"{pct(out / cur['net_ag'])} оборота дизайнеров."))
        for _, r in st[st["net_ag"] > 0].iterrows():
            L.append(("li", f"{r['store']} — {money(r['net_ag'])} ({pct(r['part_ag'])} оборота дизайнеров); "
                            f"дизайнеры дают {pct(r['share_net'])} продаж подразделения"))
        cats = by(df, "root_cat")
        L.append(("h2", "Что покупают через дизайнеров"))
        for _, r in cats[cats["net_ag"] > 0].head(5).iterrows():
            L.append(("li", f"{r['root_cat']} — {money(r['net_ag'])} ({pct(r['part_ag'])} оборота дизайнеров); "
                            f"это {pct(r['share_net'])} всех продаж категории"))
        if has_prev:
            ag_now = set(df.loc[df["is_agent"], "agent"])
            ag_was = set(prev.loc[prev["is_agent"], "agent"])
            new, gone = ag_now - ag_was, ag_was - ag_now
            L.append(("h2", f"Изменения к {prev_l}"))
            if new:
                L.append(("li", f"Новые дизайнеры (не было продаж за {prev_l}): {len(new)}, оборот "
                                f"{money(df.loc[df['agent'].isin(new), 'net'].sum())}"))
            if gone:
                L.append(("li", f"Дизайнеры без продаж в этом периоде (продавали за {prev_l}): {len(gone)}"))
            d_st = (st.set_index("store")["net_ag"]
                    - by(prev, "store").set_index("store")["net_ag"].reindex(st["store"]).fillna(0)).sort_values()
            if len(d_st):
                L.append(("li", f"Сильнее всего выросли продажи дизайнеров в «{d_st.index[-1]}» "
                                f"({'+' if d_st.iloc[-1] >= 0 else '−'}{money(abs(d_st.iloc[-1]))}), "
                                f"снизились — в «{d_st.index[0]}» ({'+' if d_st.iloc[0] >= 0 else '−'}"
                                f"{money(abs(d_st.iloc[0]))})"))
    else:
        L.append(("p", "За период продаж нет."))
    L.append(("note", "Дизайнер — продажа с заполненным полем «Агент» в 1С, в любом подразделении. Заказ — номер "
                      "заказа клиента; продажи без заказа (розница) входят в оборот, но не в число заказов."))
    r = 2
    for kind, text in L:
        if kind in ("h1", "h2", "note"):
            r += 1
        f = {"h1": font(16, True, NAVY), "sub": font(10, color=MUTED, italic=True), "h2": font(12, True, NAVY),
             "p": font(10.5), "li": font(10.5, color=TEXT_2), "note": font(9.5, color=MUTED, italic=True)}[kind]
        c = ws.cell(row=r, column=2, value=f"•  {text}" if kind == "li" else text)
        c.font = f
        c.alignment = Alignment(wrap_text=True, vertical="top", indent=1 if kind == "li" else 0)
        if kind == "h2":
            c.fill = fill(SURFACE_4)
            ws.cell(row=r, column=1).fill = fill(SURFACE_4)
        ws.row_dimensions[r].height = 16 * max(1, -(-len(text) // 100)) + 4
        r += 1

    common = {"net": "Продажи всего, ₽", "net_ag": "Через дизайнеров, ₽", "share_net": "Доля дизайнеров",
              "part_ag": "Доля в обороте дизайнеров", "orders": "Заказов всего", "orders_ag": "Заказов дизайнеров",
              "share_orders": "Доля заказов", "avg_ag": "Ср. заказ дизайнера, ₽", "agents": "Дизайнеров"}
    formats = {"Продажи всего, ₽": FMT_MONEY, "Через дизайнеров, ₽": FMT_MONEY, "Ср. заказ дизайнера, ₽": FMT_MONEY,
               "Доля дизайнеров": FMT_SHARE, "Доля в обороте дизайнеров": FMT_SHARE, "Доля заказов": FMT_SHARE,
               "Заказов всего": FMT_QTY, "Заказов дизайнеров": FMT_QTY, "Дизайнеров": FMT_QTY}

    def table_sheet(name, title, t, key, key_title, key_w, chart: bool = False):
        ws = wb.create_sheet(name)
        write(ws, t, {key: key_title, **common})
        hdr = style_table_sheet(ws, title=title, subtitle=stamp, freeze_col=2,
                                key_headers=("Через дизайнеров, ₽", "Доля дизайнеров"),
                                wrap_headers=list(common.values()))
        for h, f in formats.items():
            set_number_format(ws, hdr, [h], f)
        widths(ws, [key_w, 15, 15, 11, 13, 11, 12, 11, 15, 11])
        n = len(t)
        tot = {"Продажи всего, ₽": t["net"].sum(), "Через дизайнеров, ₽": t["net_ag"].sum(),
               "Доля дизайнеров": _share(t["net_ag"].sum(), t["net"].sum()), "Доля в обороте дизайнеров": 1.0,
               "Заказов всего": cur["orders"], "Заказов дизайнеров": cur["orders_ag"],
               "Доля заказов": cur["share_orders"], "Ср. заказ дизайнера, ₽": cur["avg_ag"],
               "Дизайнеров": cur["agents"]}
        total_row(ws, hdr, tot, formats)
        if chart and n:
            ch = BarChart()
            ch.type = "bar"
            ch.style = 10
            ch.title = "Доля дизайнеров в продажах"
            ch.y_axis.numFmt = "0%"
            ch.y_axis.majorGridlines = None
            ch.legend = None
            ch.add_data(Reference(ws, min_col=4, min_row=hdr, max_row=hdr + n), titles_from_data=True)
            ch.set_categories(Reference(ws, min_col=1, min_row=hdr + 1, max_row=hdr + n))
            ch.series[0].graphicalProperties.solidFill = "2F6656"
            ch.height, ch.width = max(6, 0.7 * n + 2), 16
            ws.add_chart(ch, f"L{hdr}")
        return ws

    table_sheet("По подразделениям", "ДИЗАЙНЕРЫ ПО ПОДРАЗДЕЛЕНИЯМ", st, "store", "Подразделение", 28, chart=True)
    table_sheet("По менеджерам", "ДИЗАЙНЕРЫ ПО МЕНЕДЖЕРАМ", by(df, "manager"), "manager", "Менеджер", 30, chart=True)
    table_sheet("По категориям", "ЧТО ПОКУПАЮТ ЧЕРЕЗ ДИЗАЙНЕРОВ", by(df, "root_cat"), "root_cat", "Раздел", 26,
                chart=True)

    # --- Дизайнеры
    ag = agents_table(df, prev)
    ws = wb.create_sheet("Дизайнеры")
    cols = {"rank": "№", "agent": "Дизайнер (агент)", "net": "Оборот, ₽", "share": "Доля в обороте дизайнеров",
            "orders": "Заказов", "avg": "Ср. заказ, ₽"}
    if has_prev:
        cols.update({"prev": f"Оборот {prev_l}, ₽", "diff": "Изменение, ₽", "status": "Статус"})
    cols.update({"main_store": "Основное подразделение", "stores_n": "Подразделений", "manager": "Основной менеджер",
                 "main_cat": "Основной раздел", "ret": "Возвраты, % продаж"})
    write(ws, ag, cols)
    hdr = style_table_sheet(ws, title="ДИЗАЙНЕРЫ (АГЕНТЫ)", subtitle=f"{len(ag)} дизайнеров · {stamp}",
                            freeze_col=3, key_headers=("Оборот, ₽",),
                            wrap_headers=[v for k, v in cols.items() if k not in ("agent", "main_store", "manager")])
    set_number_format(ws, hdr, ["Оборот, ₽", "Ср. заказ, ₽", "Изменение, ₽", f"Оборот {prev_l}, ₽"], FMT_MONEY)
    set_number_format(ws, hdr, ["Заказов", "№", "Подразделений"], FMT_QTY)
    set_number_format(ws, hdr, ["Доля в обороте дизайнеров", "Возвраты, % продаж"], FMT_SHARE)
    if has_prev:
        for cc in range(1, ws.max_column + 1):
            if ws.cell(row=hdr, column=cc).value == "Изменение, ₽":
                for rr in range(hdr + 1, ws.max_row + 1):
                    v = ws.cell(row=rr, column=cc).value
                    if isinstance(v, (int, float)) and v:
                        ws.cell(row=rr, column=cc).font = font(10, False, POS if v > 0 else EXPENSE)
    widths(ws, [5, 34, 15, 12, 9, 14] + ([15, 14, 9] if has_prev else []) + [24, 9, 26, 20, 10])

    # --- По месяцам
    months = sorted(df["month"].dropna().unique())
    if len(months) > 1:
        rows = []
        for mth in months:
            g = df[df["month"] == mth]
            a = g[g["is_agent"]]
            rows.append({"month": mth, "net": g["net"].sum(), "net_ag": a["net"].sum(),
                         "share": _share(a["net"].sum(), g["net"].sum()),
                         "orders_ag": a["order_no"].dropna().nunique(), "agents": a["agent"].nunique()})
        mt = pd.DataFrame(rows)
        ws = wb.create_sheet("По месяцам")
        write(ws, mt, {"month": "Месяц", "net": "Продажи всего, ₽", "net_ag": "Через дизайнеров, ₽",
                       "share": "Доля дизайнеров", "orders_ag": "Заказов дизайнеров", "agents": "Дизайнеров"})
        hdr = style_table_sheet(ws, title="ДИЗАЙНЕРЫ ПО МЕСЯЦАМ", subtitle=stamp, freeze_col=2,
                                key_headers=("Доля дизайнеров",), wrap_headers=("Заказов дизайнеров",))
        set_number_format(ws, hdr, ["Продажи всего, ₽", "Через дизайнеров, ₽"], FMT_MONEY)
        set_number_format(ws, hdr, ["Заказов дизайнеров", "Дизайнеров"], FMT_QTY)
        set_number_format(ws, hdr, ["Доля дизайнеров"], FMT_SHARE)
        widths(ws, [10, 16, 16, 12, 12, 11])
        n = len(mt)
        bar = BarChart()
        bar.title = "Продажи: всего и через дизайнеров"
        bar.style = 10
        bar.add_data(Reference(ws, min_col=2, max_col=3, min_row=hdr, max_row=hdr + n), titles_from_data=True)
        bar.set_categories(Reference(ws, min_col=1, min_row=hdr + 1, max_row=hdr + n))
        bar.y_axis.numFmt = "#,##0"
        bar.series[0].graphicalProperties.solidFill = "CBD9D3"
        bar.series[1].graphicalProperties.solidFill = "2F6656"
        bar.height, bar.width = 8, 18
        ws.add_chart(bar, f"H{hdr}")
        line = LineChart()
        line.title = "Доля дизайнеров в обороте"
        line.style = 12
        line.add_data(Reference(ws, min_col=4, min_row=hdr, max_row=hdr + n), titles_from_data=True)
        line.set_categories(Reference(ws, min_col=1, min_row=hdr + 1, max_row=hdr + n))
        line.y_axis.numFmt = "0%"
        line.legend = None
        line.series[0].graphicalProperties.line.solidFill = "C1663A"
        line.series[0].graphicalProperties.line.width = 28000
        line.series[0].smooth = False
        line.height, line.width = 8, 18
        ws.add_chart(line, f"H{hdr + 18}")

    # --- Детализация
    det = df[df["is_agent"]].groupby(["agent", "store", "manager", "order_no", "root_cat"], dropna=False,
                                     as_index=False)[["dt", "cr", "net"]].sum()
    det = det.sort_values(["agent", "net"], ascending=[True, False])
    ws = wb.create_sheet("Детализация")
    write(ws, det, {"agent": "Дизайнер (агент)", "store": "Подразделение", "manager": "Менеджер",
                    "order_no": "Заказ", "root_cat": "Раздел", "dt": "Продажи, ₽", "cr": "Возвраты, ₽",
                    "net": "Итого, ₽"})
    hdr = style_table_sheet(ws, title="ДЕТАЛИЗАЦИЯ ПРОДАЖ ДИЗАЙНЕРОВ",
                            subtitle=f"{len(det)} строк: дизайнер × подразделение × заказ × раздел · {stamp} · "
                                     "фильтр — по любой колонке", freeze_col=2, key_headers=("Итого, ₽",))
    set_number_format(ws, hdr, ["Продажи, ₽", "Возвраты, ₽", "Итого, ₽"], FMT_MONEY)
    widths(ws, [32, 24, 26, 15, 20, 14, 13, 14])
    if len(det):
        total_row(ws, hdr, {"Продажи, ₽": det["dt"].sum(), "Возвраты, ₽": det["cr"].sum(), "Итого, ₽": det["net"].sum()},
                  {"Продажи, ₽": FMT_MONEY, "Возвраты, ₽": FMT_MONEY, "Итого, ₽": FMT_MONEY})

    sheets = [("Выводы", "Коротко: доля дизайнеров, где оформляют заказы, что покупают, изменения"),
              ("Показатели", "15 показателей" + (f" со сравнением с {prev_l}" if has_prev else "")),
              ("По подразделениям", "Доля дизайнеров в продажах каждого подразделения, график"),
              ("По менеджерам", "Какие менеджеры работают с дизайнерами"),
              ("По категориям", "Что покупают через дизайнеров"),
              ("Дизайнеры", "Рейтинг дизайнеров: оборот, заказы, средний заказ, где и с кем работают")]
    if "По месяцам" in wb.sheetnames:
        sheets.append(("По месяцам", "Динамика оборота и доли дизайнеров, графики"))
    sheets.append(("Детализация", "Дизайнер × подразделение × заказ × раздел, с фильтрами"))
    build_toc(
        wb, title="Дизайнеры в продажах", subtitle=period,
        params="Дизайнер — продажа с заполненным полем «Агент» в 1С, в любом подразделении. "
               "Суммы — продажи за вычетом возвратов." + (f" Сравнение — с {prev_l}." if has_prev else ""),
        sheets=sheets,
        cards=[("ОБОРОТ ДИЗАЙНЕРОВ, ₽", float(cur["net_ag"]), FMT_MONEY, f"{pct(cur['share_net'])} всех продаж"),
               ("ЗАКАЗОВ ДИЗАЙНЕРОВ", int(cur["orders_ag"]), FMT_QTY, f"{pct(cur['share_orders'])} всех заказов"),
               ("СРЕДНИЙ ЗАКАЗ, ₽", float(cur["avg_ag"]), FMT_MONEY, f"без дизайнера {money(cur['avg_other'])}"),
               ("ДИЗАЙНЕРОВ", int(cur["agents"]), FMT_QTY, f"топ-{TOP_N} — {pct(cur['top_share'])} оборота")],
    )
    finalize(wb, ["Оглавление"] + [s for s, _ in sheets])
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
