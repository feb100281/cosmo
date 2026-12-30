# sales/reports/annual/data.py
"""Выборка данных для годового отчёта: продажи (отгрузки) и касса по месяцам."""
from __future__ import annotations

from datetime import date

import pandas as pd
from django.db import connection

from . import config as C

NO_STORE, NO_MANAGER, NO_CAT, NO_BRAND = "Без подразделения", "Без менеджера", "Без категории", "Не указан"


def _df(sql: str, params) -> pd.DataFrame:
    with connection.cursor() as cur:
        cur.execute(sql, params)
        cols = [c[0] for c in cur.description]
        return pd.DataFrame(cur.fetchall(), columns=cols)


def bounds() -> dict:
    """Даты, за которые в базе есть продажи и оплаты."""
    s = _df("SELECT MIN(date) AS a, MAX(date) AS b FROM sales_salesdata", [])
    c = _df("SELECT MIN(date) AS a, MAX(date) AS b FROM orders_orderscf", [])
    return {"sales_min": s["a"][0], "sales_max": s["b"][0], "cash_min": c["a"][0], "cash_max": c["b"][0]}


def sales(d1: date, d2: date) -> pd.DataFrame:
    """Продажи на уровне заказа: год, месяц, подразделение, менеджер, категория, бренд, заказ."""
    df = _df(
        """
        SELECT YEAR(s.date) AS y, MONTH(s.date) AS m,
               COALESCE(st.name, %s) AS store,
               COALESCE(mg.report_name, mg.name, %s) AS manager,
               COALESCE(r.name, c.name, %s) AS root,
               COALESCE(c.name, %s) AS cat,
               COALESCE(mf.report_name, mf.name, %s) AS brand,
               NULLIF(TRIM(s.client_order_number), '') AS order_no,
               SUM(s.dt) AS dt, SUM(s.cr) AS cr, SUM(s.quant_dt - s.quant_cr) AS qty
        FROM sales_salesdata s
        LEFT JOIN corporate_stores st ON st.id = s.store_id
        LEFT JOIN corporate_managers mg ON mg.id = s.manager_id
        LEFT JOIN corporate_items i ON i.id = s.item_id
        LEFT JOIN corporate_cattree c ON c.id = i.cat_id
        LEFT JOIN corporate_cattree r ON r.tree_id = c.tree_id AND r.level = 0
        LEFT JOIN corporate_itemmanufacturer mf ON mf.id = i.manufacturer_id
        WHERE s.date BETWEEN %s AND %s
        GROUP BY y, m, store, manager, root, cat, brand, order_no
        """,
        [NO_STORE, NO_MANAGER, NO_CAT, NO_CAT, NO_BRAND, d1, d2],
    )
    for col in ("dt", "cr", "qty"):
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)
    df["net"] = df["dt"] - df["cr"]
    return df


def cash(d1: date, d2: date) -> pd.DataFrame:
    """Касса по месяцам и подразделениям: поступления, возвраты денег, выплаты дизайнерам."""
    marks = ", ".join(["%s"] * len(C.CF_DESIGNER_TYPES))
    df = _df(
        f"""
        SELECT YEAR(date) AS y, MONTH(date) AS m, COALESCE(NULLIF(TRIM(store), ''), %s) AS store,
               SUM(CASE WHEN oper_type = %s OR register LIKE %s THEN amount ELSE 0 END) AS cash_in,
               SUM(CASE WHEN oper_type = %s OR register LIKE %s THEN ABS(amount) ELSE 0 END) AS cash_ret,
               SUM(CASE WHEN oper_type IN ({marks}) THEN ABS(amount) ELSE 0 END) AS designer
        FROM orders_orderscf
        WHERE date BETWEEN %s AND %s
        GROUP BY y, m, store
        """,
        [NO_STORE, C.CF_IN_TYPE, C.CF_IN_REGISTER, C.CF_RET_TYPE, C.CF_RET_REGISTER, *C.CF_DESIGNER_TYPES, d1, d2],
    )
    for col in ("cash_in", "cash_ret", "designer"):
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)
    return df


def available_years() -> list[int]:
    """Годы для выбора в форме: от первого года с продажами (не раньше FIRST_YEAR) до последнего."""
    b = bounds()
    if not b["sales_max"]:
        return []
    first = max(C.FIRST_YEAR, b["sales_min"].year)
    return list(range(b["sales_max"].year, first - 1, -1))
