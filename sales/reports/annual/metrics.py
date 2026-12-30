# sales/reports/annual/metrics.py
"""Показатели годового отчёта. Текущий год — по последнюю дату данных, прошлые годы — полные."""
from __future__ import annotations

from calendar import monthrange
from dataclasses import dataclass, field
from datetime import date

import pandas as pd

from . import config as C

MONTHS = ["Январь", "Февраль", "Март", "Апрель", "Май", "Июнь", "Июль", "Август", "Сентябрь", "Октябрь",
          "Ноябрь", "Декабрь"]
MONTHS_SHORT = ["янв", "фев", "мар", "апр", "май", "июн", "июл", "авг", "сен", "окт", "ноя", "дек"]


def share(a, b):
    return float(a) / float(b) if b else None


def change(cur, prev):
    return (float(cur) - float(prev)) / abs(float(prev)) if prev else None


@dataclass
class Ctx:
    year: int
    end: date                     # последняя дата текущего года, за которую есть данные
    years: list[int]              # от первого года до текущего
    cash_min: date | None         # с какой даты есть оплаты
    cash_max: date | None = None
    notes: list[str] = field(default_factory=list)

    @property
    def prev(self) -> int:
        return self.year - 1

    def window(self, y: int) -> tuple[date, date]:
        return date(y, 1, 1), (self.end if y == self.year else date(y, 12, 31))

    def cash_months(self, y: int) -> set[int]:
        """Месяцы года, за которые есть оплаты целиком."""
        if not self.cash_min:
            return set()
        d1, d2 = self.window(y)
        out = set()
        for m in range(1, 13):
            first = date(y, m, 1)
            if first < d1 or first > d2:
                continue
            if first >= self.cash_min:
                out.add(m)
        return out


def totals(s: pd.DataFrame, c: pd.DataFrame | None = None) -> dict:
    with_order = s[s["order_no"].notna() & (s["dt"] > 0)]
    orders = with_order["order_no"].nunique()
    out = {
        "net": s["net"].sum(), "dt": s["dt"].sum(), "cr": s["cr"].sum(), "qty": s["qty"].sum(),
        "orders": orders, "avg": share(with_order["net"].sum(), orders),
        "ret_share": share(s["cr"].sum(), s["dt"].sum()),
    }
    if c is not None:
        out.update({"cash_in": c["cash_in"].sum(), "cash_ret": c["cash_ret"].sum(), "designer": c["designer"].sum()})
    return out


def build(sales: pd.DataFrame, cash: pd.DataFrame, ctx: Ctx) -> dict:
    Y, P = ctx.year, ctx.prev
    cy, py = sales[sales["y"] == Y], sales[sales["y"] == P]
    cash_cm = {y: ctx.cash_months(y) for y in ctx.years}
    cash_y = {y: cash[(cash["y"] == y) & cash["m"].isin(cash_cm[y])] for y in ctx.years}
    # Сопоставимые месяцы для кэша (есть в обоих годах)
    common = sorted(cash_cm.get(Y, set()) & cash_cm.get(P, set()))
    cc_y = cash[(cash["y"] == Y) & cash["m"].isin(common)]
    cc_p = cash[(cash["y"] == P) & cash["m"].isin(common)]

    # --- KPI по годам
    years = []
    for y in ctx.years:
        t = totals(sales[sales["y"] == y], cash_y[y])
        t["year"] = y
        t["cash_full"] = len(cash_cm[y]) == len([m for m in range(1, 13) if date(y, m, 1) <= ctx.window(y)[1]])
        t["cash_any"] = bool(cash_cm[y])
        t["cash_from"] = min(cash_cm[y]) if cash_cm[y] else None
        years.append(t)

    cur, prev = totals(cy, cash_y.get(Y)), totals(py, cash_y.get(P))
    cash_cmp = {"months": common, "cur": cc_y["cash_in"].sum(), "prev": cc_p["cash_in"].sum(),
                "ret_cur": cc_y["cash_ret"].sum(), "ret_prev": cc_p["cash_ret"].sum(),
                "des_cur": cc_y["designer"].sum(), "des_prev": cc_p["designer"].sum()}

    # --- По месяцам: текущий против прошлого
    months = []
    for m in range(1, 13):
        a, b = py[py["m"] == m], cy[cy["m"] == m]
        in_cur = date(Y, m, 1) <= ctx.end
        ca = cash[(cash["y"] == P) & (cash["m"] == m)]["cash_in"].sum() if m in cash_cm.get(P, set()) else None
        cb = cash[(cash["y"] == Y) & (cash["m"] == m)]["cash_in"].sum() if m in cash_cm.get(Y, set()) else None
        months.append({"m": m, "name": MONTHS[m - 1], "net_prev": a["net"].sum(),
                       "net_cur": b["net"].sum() if in_cur else None,
                       "orders_prev": a.loc[a["order_no"].notna() & (a["dt"] > 0), "order_no"].nunique(),
                       "orders_cur": b.loc[b["order_no"].notna() & (b["dt"] > 0), "order_no"].nunique() if in_cur else None,
                       "cash_prev": ca, "cash_cur": cb, "partial": in_cur and m == ctx.end.month and ctx.end.day < monthrange(Y, m)[1]})

    # --- Подразделения
    stores = []
    names = sorted(set(cy["store"]) | set(py["store"]) | set(cc_y["store"]) | set(cc_p["store"]))
    total_delta = cur["net"] - prev["net"]
    for s in names:
        a, b = totals(py[py["store"] == s]), totals(cy[cy["store"] == s])
        stores.append({
            "name": s, "net_prev": a["net"], "net_cur": b["net"], "delta": b["net"] - a["net"],
            "chg": change(b["net"], a["net"]), "share": share(b["net"], cur["net"]),
            "contrib": share(b["net"] - a["net"], abs(total_delta)) if total_delta else None,
            "avg": b["avg"], "orders": b["orders"], "ret_share": b["ret_share"],
            "cash_prev": cc_p.loc[cc_p["store"] == s, "cash_in"].sum(),
            "cash_cur": cc_y.loc[cc_y["store"] == s, "cash_in"].sum(),
            "cash_year": cash_y[Y].loc[cash_y[Y]["store"] == s, "cash_in"].sum() if Y in cash_y else 0.0,
            "designer": cash_y[Y].loc[cash_y[Y]["store"] == s, "designer"].sum() if Y in cash_y else 0.0,
            "cash_ret": cash_y[Y].loc[cash_y[Y]["store"] == s, "cash_ret"].sum() if Y in cash_y else 0.0,
        })
    stores = [r for r in stores if r["net_cur"] or r["net_prev"] or r["cash_cur"] or r["cash_prev"]]
    stores.sort(key=lambda r: -r["net_cur"])
    for r in stores:
        r["cash_chg"] = change(r["cash_cur"], r["cash_prev"])

    # --- Подразделения по годам (отгрузки)
    store_years = []
    for s in [r["name"] for r in stores]:
        row = {"name": s}
        for y in ctx.years:
            row[y] = sales[(sales["y"] == y) & (sales["store"] == s)]["net"].sum()
        store_years.append(row)

    # --- Менеджеры
    mgrs = []
    for mname in sorted(set(cy["manager"]) | set(py["manager"])):
        a, b = totals(py[py["manager"] == mname]), totals(cy[cy["manager"] == mname])
        main_store = cy[cy["manager"] == mname].groupby("store")["net"].sum().sort_values(ascending=False)
        mgrs.append({"name": mname, "net_prev": a["net"], "net_cur": b["net"], "chg": change(b["net"], a["net"]),
                     "delta": b["net"] - a["net"], "orders": b["orders"], "avg": b["avg"],
                     "share": share(b["net"], cur["net"]),
                     "store": main_store.index[0] if len(main_store) else "",
                     "status": "новый" if not a["net"] and b["net"] else ("нет продаж" if a["net"] and not b["net"] else "")})
    mgrs.sort(key=lambda r: -r["net_cur"])
    top_m = [r for r in mgrs if r["net_cur"] > 0][: C.TOP_MANAGERS]
    rest = [r for r in mgrs if r not in top_m]
    mgr_rest = None
    if rest:
        mgr_rest = {"name": f"Остальные ({len(rest)})", "net_prev": sum(r["net_prev"] for r in rest),
                    "net_cur": sum(r["net_cur"] for r in rest), "orders": sum(r["orders"] for r in rest)}
        mgr_rest["chg"] = change(mgr_rest["net_cur"], mgr_rest["net_prev"])
        mgr_rest["share"] = share(mgr_rest["net_cur"], cur["net"])

    # --- Категории
    def by(col, df_c, df_p):
        keys = sorted(set(df_c[col]) | set(df_p[col]))
        out = []
        for k in keys:
            a, b = df_p[df_p[col] == k]["net"].sum(), df_c[df_c[col] == k]["net"].sum()
            out.append({"name": k, "prev": a, "cur": b, "delta": b - a, "chg": change(b, a),
                        "share": share(b, cur["net"]), "share_prev": share(a, prev["net"])})
        return sorted(out, key=lambda r: -r["cur"])

    roots = by("root", cy, py)
    cats = by("cat", cy, py)
    brands = by("brand", cy, py)
    movers_up = sorted([r for r in cats if r["delta"] > 0], key=lambda r: -r["delta"])[:6]
    movers_down = sorted([r for r in cats if r["delta"] < 0], key=lambda r: r["delta"])[:6]

    # --- Помесячно по годам (для графика динамики)
    monthly_years = {y: [sales[(sales["y"] == y) & (sales["m"] == m)]["net"].sum()
                         if date(y, m, 1) <= ctx.window(y)[1] else None for m in range(1, 13)] for y in ctx.years}

    m = {
        "ctx": ctx, "cur": cur, "prev": prev, "years": years, "cash_cmp": cash_cmp, "months": months,
        "stores": stores, "store_years": store_years, "managers": top_m, "mgr_rest": mgr_rest,
        "mgr_all": mgrs, "roots": roots, "cats": cats, "brands": brands[: C.TOP_BRANDS],
        "movers_up": movers_up, "movers_down": movers_down, "monthly_years": monthly_years,
    }
    m["insights"] = insights(m)
    return m


# ---------------------------------------------------------------- выводы

def _money(v) -> str:
    if v is None:
        return "—"
    a = abs(v)
    sign = "−" if v < 0 else ""
    if a >= 1e9:
        return f"{sign}{a / 1e9:.2f}".replace(".", ",") + "\u00a0млрд\u00a0₽"
    if a >= 1e6:
        return f"{sign}{a / 1e6:.1f}".replace(".", ",") + "\u00a0млн\u00a0₽"
    if a >= 1e3:
        return f"{sign}{a / 1e3:.0f}\u00a0тыс.\u00a0₽"
    return f"{sign}{a:.0f}\u00a0₽"


def _pct(v, signed=True) -> str:
    if v is None:
        return "—"
    s = f"{abs(v) * 100:.1f}".replace(".", ",") + "%"
    return (("+" if v > 0 else "−" if v < 0 else "") + s) if signed else s


def insights(m: dict) -> list[str]:
    ctx, cur, prev = m["ctx"], m["cur"], m["prev"]
    Y, P = ctx.year, ctx.prev
    out = []
    if not prev["net"]:
        orders = f"{cur['orders']:,}".replace(",", "\u00a0")
        out.append(f"Отгрузки {Y} года — {_money(cur['net'])}, заказов с отгрузкой — {orders}, "
                   f"средний чек {_money(cur['avg'])}.")
        if m["stores"]:
            top = m["stores"][0]
            out.append(f"Крупнейшее подразделение — «{top['name']}»: {_pct(top['share'], False)} отгрузок.")
        out.append(f"Данных о продажах за {P} год в базе нет, поэтому сравнение с прошлым годом не выполняется.")
        return out
    ch = change(cur["net"], prev["net"])
    if ch is not None:
        word = "выросли" if ch >= 0 else "снизились"
        out.append(f"Отгрузки {Y} года {word} на {_pct(abs(ch), False)} к {P} году: "
                   f"{_money(cur['net'])} против {_money(prev['net'])}.")
    if cur["orders"] and prev["orders"]:
        out.append(f"Заказов с отгрузкой — {cur['orders']:,}".replace(",", "\u00a0")
                   + f" ({_pct(change(cur['orders'], prev['orders']))}), средний чек {_money(cur['avg'])} "
                     f"({_pct(change(cur['avg'], prev['avg']))}).")
    cc = m["cash_cmp"]
    if cc["months"] and cc["prev"]:
        rng = f"{MONTHS_SHORT[cc['months'][0] - 1]}–{MONTHS_SHORT[cc['months'][-1] - 1]}"
        out.append(f"Поступления денег за сопоставимые месяцы ({rng}) — {_money(cc['cur'])}, "
                   f"{_pct(change(cc['cur'], cc['prev']))} к {P} году.")
    st = [r for r in m["stores"] if r["delta"]]
    if st:
        up = max(st, key=lambda r: r["delta"])
        dn = min(st, key=lambda r: r["delta"])
        if up["delta"] > 0:
            out.append(f"Больше всего прибавило подразделение «{up['name']}»: +{_money(up['delta'])} "
                       f"({_pct(up['chg'])}).")
        if dn["delta"] < 0:
            out.append(f"Сильнее всего снизилось «{dn['name']}»: {_money(dn['delta'])} ({_pct(dn['chg'])}).")
    if m["movers_up"]:
        r = m["movers_up"][0]
        out.append(f"Главный рост среди категорий — «{r['name']}»: +{_money(r['delta'])}.")
    if m["movers_down"]:
        r = m["movers_down"][0]
        out.append(f"Главное снижение — «{r['name']}»: {_money(r['delta'])}.")
    if cur["ret_share"] is not None and prev["ret_share"] is not None:
        d = (cur["ret_share"] - prev["ret_share"]) * 100
        out.append(f"Возвраты товара — {_pct(cur['ret_share'], False)} от продаж "
                   f"({'+' if d >= 0 else '−'}{abs(d):.1f} п.п. к {P} году).".replace(".", ",", 1))
    return out
