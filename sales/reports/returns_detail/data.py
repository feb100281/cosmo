# sales/reports/returns_detail/data.py
"""Возвраты за период: деньги клиентам (как в газете и ДДС) и возврат товара (продажи)."""
from __future__ import annotations

from datetime import date

import pandas as pd
from django.db import connection

RET_OPER = "Возврат оплаты клиенту (продажа товаров, работ, услуг)"
RET_RETAIL = "Отчет о розничных возвратах%"
NO_STORE = "Без подразделения"


def _df(sql: str, params) -> pd.DataFrame:
    with connection.cursor() as cur:
        cur.execute(sql, params)
        cols = [c[0] for c in cur.description]
        return pd.DataFrame(cur.fetchall(), columns=cols)


def _store_filter(col: str, store: str | None) -> tuple[str, list]:
    if not store:
        return "", []
    return f" AND LOWER(TRIM(COALESCE({col}, ''))) = %s", [store.strip().lower()]


def money_returns(d1: date, d2: date, store: str | None = None) -> pd.DataFrame:
    """Каждая операция возврата денег из orders_orderscf — тот же отбор, что в газете."""
    extra, p = _store_filter("cf.store", store)
    df = _df(
        f"""
        SELECT cf.date, TRIM(cf.store) AS store, cf.register, cf.oper_type, cf.oper_name, cf.cash_deck,
               cf.doc_number, cf.amount, cf.order_guid, o.number AS order_number, o.client, o.manager
        FROM orders_orderscf cf
        LEFT JOIN mv_orders_summary_table o ON o.order_id = cf.order_guid
        WHERE cf.date BETWEEN %s AND %s
          AND (cf.oper_type = %s OR cf.register LIKE %s){extra}
        ORDER BY TRIM(cf.store), cf.date, cf.doc_number
        """,
        [d1, d2, RET_OPER, RET_RETAIL, *p],
    )
    if df.empty:
        return df
    df["amount"] = pd.to_numeric(df["amount"], errors="coerce").fillna(0.0)
    df["store"] = df["store"].fillna("").replace("", NO_STORE)
    df["kind"] = df["register"].fillna("").str.startswith("Отчет о розничных возвратах").map(
        {True: "Розничный возврат (касса)", False: "Возврат оплаты клиенту"})
    df["in_report"] = df["store"] != NO_STORE
    return df


def goods_returns(d1: date, d2: date, store: str | None = None) -> pd.DataFrame:
    """Возврат товара по данным продаж (sales_salesdata.cr) — это не деньги."""
    extra, p = _store_filter("st.name", store)
    df = _df(
        f"""
        SELECT s.date, COALESCE(st.name, %s) AS store, s.client_order_number AS order_number,
               i.fullname, i.article, s.quant_cr AS qty, s.cr AS amount
        FROM sales_salesdata s
        LEFT JOIN corporate_stores st ON st.id = s.store_id
        LEFT JOIN corporate_items i ON i.id = s.item_id
        WHERE s.date BETWEEN %s AND %s AND (s.cr <> 0 OR s.quant_cr <> 0){extra}
        ORDER BY store, s.date
        """,
        [NO_STORE, d1, d2, *p],
    )
    for c in ("qty", "amount"):
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0.0)
    return df


def store_names() -> list[str]:
    df = _df("SELECT DISTINCT TRIM(store) AS s FROM orders_orderscf WHERE store IS NOT NULL AND TRIM(store) <> '' "
             "ORDER BY 1", [])
    return df["s"].tolist()
