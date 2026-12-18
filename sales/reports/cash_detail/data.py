# sales/reports/cash_detail/data.py
"""Поступления денег за период: поступления от клиентов и розничные продажи по кассе."""
from __future__ import annotations

from datetime import date

import pandas as pd
from django.db import connection

IN_OPER = "Поступление оплаты от клиента (продажа товаров, работ, услуг)"
IN_RETAIL = "Отчет о розничных продажах%"
NO_STORE = "Без подразделения"


def _norm(v) -> str:
    return " ".join(str(v or "").split()).casefold()


def cash_in(d1: date, d2: date, store: str | None = None) -> pd.DataFrame:
    """Каждая операция поступления; store — подразделение операции или заказа."""
    with connection.cursor() as cur:
        cur.execute(
            """
            SELECT cf.date, TRIM(cf.store) AS store, cf.register, cf.oper_type, cf.cash_deck, cf.doc_number,
                   cf.amount, cf.order_guid, o.number AS order_number, o.client, o.manager,
                   TRIM(o.store) AS order_store
            FROM orders_orderscf cf
            LEFT JOIN mv_orders_summary_table o ON o.order_id = cf.order_guid
            WHERE cf.date BETWEEN %s AND %s
              AND (cf.oper_type = %s OR cf.register LIKE %s)
            ORDER BY TRIM(cf.store), cf.date, cf.doc_number
            """,
            [d1, d2, IN_OPER, IN_RETAIL],
        )
        cols = [c[0] for c in cur.description]
        df = pd.DataFrame(cur.fetchall(), columns=cols)
    if df.empty:
        return df
    df["amount"] = pd.to_numeric(df["amount"], errors="coerce").fillna(0.0)
    df["store"] = df["store"].fillna("").replace("", NO_STORE)
    df["kind"] = df["register"].fillna("").str.startswith("Отчет о розничных продажах").map(
        {True: "Розница (касса)", False: "Оплата от клиента"})
    has_order = df["order_store"].notna() & (df["order_store"].astype(str).str.strip() != "")
    df["mismatch"] = has_order & (df["store"].map(_norm) != df["order_store"].map(_norm))
    if store:
        key = _norm(store)
        df = df[(df["store"].map(_norm) == key) | (df["order_store"].map(_norm) == key)].reset_index(drop=True)
    return df


def store_names() -> list[str]:
    with connection.cursor() as cur:
        cur.execute("SELECT DISTINCT TRIM(store) FROM orders_orderscf WHERE store IS NOT NULL AND TRIM(store) <> '' "
                    "ORDER BY 1")
        return [r[0] for r in cur.fetchall()]
