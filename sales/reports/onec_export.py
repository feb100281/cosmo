# sales/reports/onec_export.py
"""Выгрузка продаж за период в формате отчёта о продажах 1С (для загрузки в другие системы)."""
from __future__ import annotations

from datetime import date
from io import BytesIO

from django.db import connection

MAX_DATE = date(2025, 3, 31)   # выгрузка исторических продаж: не позже этой даты

COLUMNS = ["Регистратор", "Дата документа", "Подразделение", "Склад", "Группа номенклатуры", "Вид номенклатуры",
           "Артикул", "Штрихкод", "Марка (бренд)", "Номенклатура", "Характеристика", "GUID_Номенклатуры",
           "GUID_Характеристики", "Количество", "Выручка", "Себестоимость товаров", "Менеджер",
           "Номер Заказа клиента"]

SQL = """
    SELECT s.date, s.dt, s.cr, s.quant_dt, s.quant_cr,
           NULLIF(TRIM(s.client_order_number), '') AS order_no,
           s.warehouse, s.spec,
           st.name AS store, m.name AS manager,
           i.article, i.fullname, i.guid, i.onec_cat, i.onec_subcat,
           c.name AS cat, sc.name AS subcat, br.name AS brand,
           COALESCE(b.barcode, (
               SELECT MIN(bb.barcode) FROM corporate_items_barcode ib
               JOIN corporate_barcode bb ON bb.id = ib.barcode_id
               WHERE ib.items_id = i.id
           )) AS barcode
    FROM sales_salesdata s
    JOIN corporate_items i ON i.id = s.item_id
    LEFT JOIN corporate_stores st ON st.id = s.store_id
    LEFT JOIN corporate_managers m ON m.id = s.manager_id
    LEFT JOIN corporate_barcode b ON b.id = s.barcode_id
    LEFT JOIN corporate_cattree c ON c.id = i.cat_id
    LEFT JOIN corporate_subcategory sc ON sc.id = i.subcat_id
    LEFT JOIN corporate_itembrend br ON br.id = i.brend_id
    WHERE s.date BETWEEN %s AND %s
      AND (s.dt <> 0 OR s.cr <> 0 OR s.quant_dt <> 0 OR s.quant_cr <> 0)
    ORDER BY s.date, order_no, i.fullname
"""


def _txt(v) -> str | None:
    s = str(v).strip() if v is not None else ""
    return s or None


def _registrar(is_return: bool, order_no: str | None, d: date) -> str:
    """Вид документа дословно как в 1С; номер — номер заказа клиента; время в базе не хранится."""
    when = f"от {d:%d.%m.%Y} 0:00:00"
    if order_no:
        kind = "Возврат товаров от клиента" if is_return else "Реализация товаров и услуг"
        return f"{kind} {order_no} {when}"
    kind = "Отчет о розничных возвратах" if is_return else "Отчет о розничных продажах"
    return f"{kind} {when}"


def build_onec_sales_xlsx(d1: date, d2: date) -> tuple[bytes, int]:
    """Файл и число строк. Одна строка — одна позиция; первая строка — заголовки, без итогов."""
    from openpyxl import Workbook

    wb = Workbook(write_only=True)
    ws = wb.create_sheet("Лист_1")
    ws.append(COLUMNS)
    n = 0
    with connection.cursor() as cur:
        cur.execute(SQL, [d1, d2])
        while True:
            batch = cur.fetchmany(5000)
            if not batch:
                break
            for (d, dt, cr, q_dt, q_cr, order_no, warehouse, spec, store, manager, article, fullname, guid,
                 onec_cat, onec_subcat, cat, subcat, brand, barcode) in batch:
                dt, cr = float(dt or 0), float(cr or 0)
                q_dt, q_cr = float(q_dt or 0), float(q_cr or 0)
                is_return = cr > 0 or (dt == 0 and q_cr > 0)
                qty = -q_cr if is_return else q_dt
                revenue = dt - cr
                ws.append([
                    _registrar(is_return, _txt(order_no), d),
                    f"{d:%d.%m.%Y}",
                    _txt(store), _txt(warehouse),
                    _txt(onec_cat) or _txt(cat), _txt(onec_subcat) or _txt(subcat),
                    _txt(article), _txt(barcode), _txt(brand), _txt(fullname), _txt(spec), _txt(guid),
                    None,
                    qty, round(revenue, 2), None,
                    _txt(manager), _txt(order_no),
                ])
                n += 1
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue(), n
