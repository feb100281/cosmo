# sales/reports/annual/render.py
"""HTML годового отчёта для WeasyPrint: А4, строгий деловой стиль."""
from __future__ import annotations

from datetime import datetime
from html import escape
from pathlib import Path

from . import charts
from . import config as C
from .metrics import MONTHS_SHORT, _money, _pct, change, share

BASE = Path(__file__).resolve().parent
NB = "\u00a0"


def e(v) -> str:
    return escape("" if v is None else str(v))


def num(v) -> str:
    if v is None:
        return "–"
    return f"{v:,.0f}".replace(",", NB).replace("-", "−") if abs(v) >= 0.5 else "–"


def mln(v) -> str:
    if v is None or abs(v) < 500:
        return "–"
    return f"{v / 1e6:,.1f}".replace(",", NB).replace(".", ",").replace("-", "−")


def pct_cell(v, good_up=True) -> str:
    if v is None:
        return '<td class="n muted">–</td>'
    cls = "pos" if (v > 0) == good_up else "neg"
    if abs(v) < 0.0005:
        cls = "muted"
    return f'<td class="n {cls}">{e(_pct(v))}</td>'


def share_txt(v) -> str:
    return "–" if v is None else f"{v * 100:.1f}".replace(".", ",") + "%"


def section(title: str, note: str = "") -> str:
    n = f'<div class="sec-note">{e(note)}</div>' if note else ""
    return f'<h2>{e(title)}</h2>{n}'


def table(head: list[tuple[str, str]], rows: list[str], foot: str = "", cls: str = "") -> str:
    th = "".join(f'<th class="{c}">{t}</th>' for t, c in head)
    tf = f"<tfoot>{foot}</tfoot>" if foot else ""
    return f'<table class="t {cls}"><thead><tr>{th}</tr></thead><tbody>{"".join(rows)}</tbody>{tf}</table>'


def kpi(label: str, value: str, sub: str = "") -> str:
    return f'<td><div class="k-l">{e(label)}</div><div class="k-v">{value}</div><div class="k-s">{sub}</div></td>'


def chg_sub(cur, prev, label, good_up=True) -> str:
    c = change(cur, prev)
    if c is None:
        return f'<span class="muted">нет данных за {e(label)}</span>'
    cls = "pos" if (c > 0) == good_up else "neg"
    return f'<span class="{cls}">{e(_pct(c))}</span> к {e(label)}'


# ---------------------------------------------------------------- разделы

def cover(m: dict) -> str:
    ctx, cur, prev = m["ctx"], m["cur"], m["prev"]
    Y, P = ctx.year, ctx.prev
    cc = m["cash_cmp"]
    full = ctx.end.month == 12 and ctx.end.day == 31
    period = f"01.01.{Y} — {ctx.end:%d.%m.%Y}" + ("" if full else " (год не закрыт)")
    cash_label = (f"{MONTHS_SHORT[cc['months'][0] - 1]}–{MONTHS_SHORT[cc['months'][-1] - 1]} {P}"
                  if cc["months"] else str(P))
    k1 = "".join([
        kpi("Отгрузки", _money(cur["net"]), chg_sub(cur["net"], prev["net"], f"{P} г.")),
        kpi("Поступления денег", _money(cur.get("cash_in")),
            chg_sub(cc["cur"], cc["prev"], cash_label) if cc["months"] else '<span class="muted">нет данных для сравнения</span>'),
        kpi("Заказов с отгрузкой", num(cur["orders"]), chg_sub(cur["orders"], prev["orders"], f"{P} г.")),
        kpi("Средний чек", _money(cur["avg"]), chg_sub(cur["avg"], prev["avg"], f"{P} г.")),
    ])
    k2 = "".join([
        kpi("Возвраты товара", _money(cur["cr"]),
            f'{share_txt(cur["ret_share"])} от продаж; в {P} г. {share_txt(prev["ret_share"])}'),
        kpi("Возвраты денег", _money(cur.get("cash_ret")),
            chg_sub(cc["ret_cur"], cc["ret_prev"], cash_label, good_up=False) if cc["months"] else ""),
        kpi("Выплаты дизайнерам", _money(cur.get("designer")),
            chg_sub(cc["des_cur"], cc["des_prev"], cash_label, good_up=False) if cc["months"] else ""),
        kpi("Продано, шт.", num(cur["qty"]), chg_sub(cur["qty"], prev["qty"], f"{P} г.")),
    ])
    ins = "".join(f"<li>{e(t)}</li>" for t in m["insights"])
    toc = "".join(f"<li><span>{e(t)}</span></li>" for t in [
        f"{Y} против {P}", "Подразделения", "Менеджеры", "Категории и бренды",
        f"Динамика {ctx.years[0]}–{Y}", "Возвраты и выплаты дизайнерам", "Методика"])
    return f"""
    <section class="cover">
      <div class="masthead"><span class="brand">{e(C.BRAND)}</span><span class="doc">{e(C.REPORT_TITLE)} {Y}</span></div>
      <h1>{e(C.REPORT_TITLE)} за {Y} год</h1>
      <div class="lead">Отгрузки, поступления денег, подразделения, менеджеры и категории · {e(period)}<br>
        Сравнение — с полным {P} годом и динамика с {ctx.years[0]} года</div>
      <table class="kpis"><tr>{k1}</tr><tr>{k2}</tr></table>
      {section("Главное")}
      <ul class="insights">{ins}</ul>
      <table class="cover-bottom"><tr>
        <td style="width:52%">{section("Содержание")}<ol class="toc">{toc}</ol></td>
        <td style="padding-left:6mm">{section("Отгрузки по годам", "млн ₽")}
          <div class="chart">{charts.years_bars(m["years"], Y, width=3.2, height=1.7)}</div></td>
      </tr></table>
    </section>"""


def year_vs_prev(m: dict) -> str:
    ctx, cur, prev, cc = m["ctx"], m["cur"], m["prev"], m["cash_cmp"]
    Y, P = ctx.year, ctx.prev
    rows = []

    def row(label, a, b, fmt=_money, good_up=True, note=""):
        d = (b - a) if (a is not None and b is not None) else None
        rows.append(f'<tr><td>{e(label)}{f"<span class=fn>{e(note)}</span>" if note else ""}</td>'
                    f'<td class="n">{fmt(a)}</td><td class="n b">{fmt(b)}</td>'
                    f'<td class="n">{fmt(d) if d is not None else "–"}</td>'
                    f'{pct_cell(change(b, a) if a else None, good_up)}</tr>')

    row("Отгрузки, за вычетом возвратов", prev["net"], cur["net"])
    row("Продажи (без учёта возвратов)", prev["dt"], cur["dt"])
    row("Возвраты товара", prev["cr"], cur["cr"], good_up=False)
    row("Заказов с отгрузкой", prev["orders"], cur["orders"], fmt=num)
    row("Средний чек", prev["avg"], cur["avg"])
    row("Продано, шт.", prev["qty"], cur["qty"], fmt=num)
    if cc["months"]:
        rng = f"{MONTHS_SHORT[cc['months'][0] - 1]}–{MONTHS_SHORT[cc['months'][-1] - 1]}"
        row("Поступления денег", cc["prev"], cc["cur"], note=f" ({rng})")
        row("Возвраты денег клиентам", cc["ret_prev"], cc["ret_cur"], good_up=False, note=f" ({rng})")
        row("Выплаты дизайнерам", cc["des_prev"], cc["des_cur"], good_up=False, note=f" ({rng})")
    kpi_t = table([("Показатель", ""), (f"{P}", "n"), (f"{Y}", "n"), ("Изменение, ₽", "n"), ("Изменение", "n")], rows,
                  cls="compact")

    mrows = []
    for r in m["months"]:
        mark = "*" if r["partial"] else ""
        mrows.append(
            f'<tr><td>{e(r["name"])}{mark}</td><td class="n">{mln(r["net_prev"])}</td>'
            f'<td class="n b">{mln(r["net_cur"])}</td>'
            f'{pct_cell(change(r["net_cur"], r["net_prev"]) if r["net_cur"] is not None else None)}'
            f'<td class="n sep">{mln(r["cash_prev"])}</td><td class="n b">{mln(r["cash_cur"])}</td>'
            f'{pct_cell(change(r["cash_cur"], r["cash_prev"]) if r["cash_cur"] is not None and r["cash_prev"] else None)}'
            f'<td class="n sep">{num(r["orders_prev"])}</td><td class="n">{num(r["orders_cur"])}</td></tr>')
    tot_cash_prev = sum(r["cash_prev"] or 0 for r in m["months"])
    tot_cash_cur = sum(r["cash_cur"] or 0 for r in m["months"])
    foot = (f'<tr><td>Итого</td><td class="n">{mln(prev["net"])}</td><td class="n">{mln(cur["net"])}</td>'
            f'{pct_cell(change(cur["net"], prev["net"]))}<td class="n sep">{mln(tot_cash_prev)}</td>'
            f'<td class="n">{mln(tot_cash_cur)}</td><td class="n"></td>'
            f'<td class="n sep">{num(prev["orders"])}</td><td class="n">{num(cur["orders"])}</td></tr>')
    if cc["months"] and (len(cc["months"]) < 12 or tot_cash_prev != cc["prev"]):
        rng = f"{MONTHS_SHORT[cc['months'][0] - 1]}–{MONTHS_SHORT[cc['months'][-1] - 1]}"
        foot += (f'<tr class="cmp"><td>Кэш сопоставимо ({rng})</td><td></td><td></td><td></td>'
                 f'<td class="n sep">{mln(cc["prev"])}</td><td class="n">{mln(cc["cur"])}</td>'
                 f'{pct_cell(change(cc["cur"], cc["prev"]))}<td class="sep"></td><td></td></tr>')
    m_t = table([("Месяц", ""), (f"Отгрузки {P}", "n"), (f"{Y}", "n"), ("Изм.", "n"),
                 (f"Кэш {P}", "n sep"), (f"{Y}", "n"), ("Изм.", "n"), (f"Заказы {P}", "n sep"), (f"{Y}", "n")],
                mrows, foot, cls="compact")
    partial = next((r for r in m["months"] if r["partial"]), None)
    note = (f"Суммы в таблице по месяцам — млн ₽. * {partial['name']} {Y} — по {ctx.end:%d.%m}. "
            if partial else "Суммы в таблице по месяцам — млн ₽. ")
    if ctx.cash_min:
        note += f"Поступления денег в базе — с {ctx.cash_min:%d.%m.%Y}, поэтому кэш сравнивается только за месяцы, где он есть в обоих годах."
    return f"""
    <section class="page">
      {section(f"{Y} против {P}", f"Текущий год — по {ctx.end:%d.%m.%Y}, {P} — полный год")}
      {kpi_t}
      {section("По месяцам", "Отгрузки, млн ₽")}
      <div class="chart">{charts.months_compare(m["months"], Y, P)}</div>
      {m_t}
      <p class="note">{e(note)}</p>
    </section>"""


def stores_page(m: dict) -> str:
    ctx, cur, prev, cc = m["ctx"], m["cur"], m["prev"], m["cash_cmp"]
    Y, P = ctx.year, ctx.prev
    rows = []
    for r in m["stores"]:
        rows.append(
            f'<tr><td>{e(r["name"])}</td><td class="n">{mln(r["net_prev"])}</td><td class="n b">{mln(r["net_cur"])}</td>'
            f'{pct_cell(r["chg"])}<td class="n">{mln(r["delta"])}</td><td class="n">{share_txt(r["share"])}</td>'
            f'<td class="n">{num(r["orders"])}</td><td class="n">{num(r["avg"])}</td>'
            f'<td class="n sep">{mln(r["cash_prev"]) if cc["months"] else "–"}</td>'
            f'<td class="n b">{mln(r["cash_cur"]) if cc["months"] else "–"}</td>{pct_cell(r["cash_chg"])}</tr>')
    foot = (f'<tr><td>Итого</td><td class="n">{mln(prev["net"])}</td><td class="n">{mln(cur["net"])}</td>'
            f'{pct_cell(change(cur["net"], prev["net"]))}<td class="n">{mln(cur["net"] - prev["net"])}</td>'
            f'<td class="n">100%</td><td class="n">{num(cur["orders"])}</td><td class="n">{num(cur["avg"])}</td>'
            f'<td class="n sep">{mln(cc["prev"]) if cc["months"] else "–"}</td>'
            f'<td class="n">{mln(cc["cur"]) if cc["months"] else "–"}</td>{pct_cell(change(cc["cur"], cc["prev"]))}</tr>')
    rng = (f"{MONTHS_SHORT[cc['months'][0] - 1]}–{MONTHS_SHORT[cc['months'][-1] - 1]}" if cc["months"] else "")
    t = table([("Подразделение", ""), (f"Отгрузки {P}", "n"), (f"{Y}", "n"), ("Изм.", "n"), ("Прирост", "n"),
               ("Доля", "n"), ("Заказов", "n"), ("Ср. чек, ₽", "n"),
               (f"Кэш {P}" + (f"<br><span class=thn>{rng}</span>" if rng else ""), "n sep"), (f"{Y}", "n"), ("Изм.", "n")],
              rows, foot, cls="compact")
    return f"""
    <section class="page">
      {section("Подразделения", f"Отгрузки {Y} против {P}, млн ₽")}
      <div class="chart">{charts.stores_compare(m["stores"], Y, P)}</div>
      {t}
      <p class="note">Отгрузки, прирост и кэш — млн ₽. «Прирост» — изменение отгрузок подразделения в рублях.
      Кэш сравнивается за месяцы, где оплаты есть в обоих годах{f" ({rng})" if rng else ""}.</p>
    </section>"""


def managers_page(m: dict) -> str:
    ctx = m["ctx"]
    Y, P = ctx.year, ctx.prev
    rows = []
    for r in m["managers"]:
        tag = f'<span class="tag">{e(r["status"])}</span>' if r["status"] else ""
        rows.append(f'<tr><td>{e(r["name"])}{tag}</td><td class="muted small">{e(r["store"])}</td>'
                    f'<td class="n">{mln(r["net_prev"])}</td><td class="n b">{mln(r["net_cur"])}</td>{pct_cell(r["chg"])}'
                    f'<td class="n">{share_txt(r["share"])}</td><td class="n">{num(r["orders"])}</td>'
                    f'<td class="n">{num(r["avg"])}</td></tr>')
    rr = m["mgr_rest"]
    if rr:
        rows.append(f'<tr class="rest"><td>{e(rr["name"])}</td><td></td><td class="n">{mln(rr["net_prev"])}</td>'
                    f'<td class="n">{mln(rr["net_cur"])}</td>{pct_cell(rr["chg"])}<td class="n">{share_txt(rr["share"])}</td>'
                    f'<td class="n">{num(rr["orders"])}</td><td></td></tr>')
    cur, prev = m["cur"], m["prev"]
    foot = (f'<tr><td>Итого</td><td></td><td class="n">{mln(prev["net"])}</td><td class="n">{mln(cur["net"])}</td>'
            f'{pct_cell(change(cur["net"], prev["net"]))}<td class="n">100%</td><td class="n">{num(cur["orders"])}</td>'
            f'<td class="n">{num(cur["avg"])}</td></tr>')
    t = table([("Менеджер", ""), ("Основное подразделение", ""), (f"Отгрузки {P}", "n"), (f"{Y}", "n"),
               ("Изм.", "n"), ("Доля", "n"), ("Заказов", "n"), ("Ср. чек, ₽", "n")], rows, foot, cls="compact")
    new = [r["name"] for r in m["mgr_all"] if r["status"] == "новый"]
    gone = [r["name"] for r in m["mgr_all"] if r["status"] == "нет продаж"]
    extra = ""
    if new:
        extra += f"<p class='note'><b>Новые в {Y} году:</b> {e(', '.join(new))}.</p>"
    if gone:
        extra += f"<p class='note'><b>Без продаж в {Y} году (продавали в {P}):</b> {e(', '.join(gone))}.</p>"
    return f"""
    <section class="page">
      {section("Менеджеры", f"Отгрузки {Y} против {P}, млн ₽; топ-{C.TOP_MANAGERS} по отгрузкам {Y} года")}
      {t}{extra}
    </section>"""


def categories_page(m: dict) -> str:
    ctx = m["ctx"]
    Y, P = ctx.year, ctx.prev

    def rows_of(items, limit=None):
        out = []
        for r in items[:limit] if limit else items:
            out.append(f'<tr><td>{e(r["name"])}</td><td class="n">{mln(r["prev"])}</td><td class="n b">{mln(r["cur"])}</td>'
                       f'{pct_cell(r["chg"])}<td class="n">{mln(r["delta"])}</td><td class="n">{share_txt(r["share"])}</td>'
                       f'<td class="n muted">{share_txt(r["share_prev"])}</td></tr>')
        return out

    head = [("", ""), (f"{P}", "n"), (f"{Y}", "n"), ("Изм.", "n"), ("Прирост", "n"), (f"Доля {Y}", "n"),
            (f"Доля {P}", "n")]
    roots = table([("Раздел", "")] + head[1:], rows_of([r for r in m["roots"] if r["cur"] or r["prev"]]), cls="compact")

    def mover_rows(items):
        return [f'<tr><td>{e(r["name"])}</td><td class="n">{mln(r["prev"])}</td><td class="n b">{mln(r["cur"])}</td>'
                f'<td class="n {"pos" if r["delta"] > 0 else "neg"}">{mln(r["delta"])}</td></tr>' for r in items]

    mh = [("Категория", ""), (f"{P}", "n"), (f"{Y}", "n"), ("Прирост", "n")]
    up = table(mh, mover_rows(m["movers_up"]) or ['<tr><td colspan="4" class="muted">—</td></tr>'], cls="compact")
    down = table(mh, mover_rows(m["movers_down"]) or ['<tr><td colspan="4" class="muted">—</td></tr>'], cls="compact")
    brands = table([("Бренд (производитель)", "")] + head[1:], rows_of(m["brands"]), cls="compact")
    return f"""
    <section class="page">
      {section("Категории и бренды", f"Отгрузки по разделам каталога, {Y} против {P}, млн ₽")}
      {roots}
      <table class="two"><tr>
        <td>{section("Рост: категории")}{up}</td>
        <td>{section("Снижение: категории")}{down}</td>
      </tr></table>
      {section(f"Бренды: топ-{C.TOP_BRANDS} по отгрузкам {Y}")}
      {brands}
    </section>"""


def dynamics_page(m: dict) -> str:
    ctx = m["ctx"]
    Y = ctx.year
    ys = [r["year"] for r in m["years"]]

    def line(label, key, fmt=mln, cash=False):
        cells = []
        for r in m["years"]:
            v = r.get(key)
            if cash and not r["cash_any"]:
                cells.append('<td class="n muted">нет данных</td>')
            else:
                star = "*" if cash and not r["cash_full"] else ""
                cells.append(f'<td class="n{" b" if r["year"] == Y else ""}">{fmt(v)}{star}</td>')
        return f"<tr><td>{e(label)}</td>{''.join(cells)}</tr>"

    def growth(key):
        cells = ['<td class="n muted">–</td>']
        for a, b in zip(m["years"], m["years"][1:]):
            cells.append(pct_cell(change(b[key], a[key])))
        return f"<tr class='sub'><td>изменение отгрузок</td>{''.join(cells)}</tr>"

    rows = [line("Отгрузки, млн ₽", "net"), growth("net"), line("Заказов с отгрузкой", "orders", num),
            line("Средний чек, ₽", "avg", num), line("Возвраты товара, млн ₽", "cr"),
            line("Доля возвратов", "ret_share", share_txt), line("Продано, шт.", "qty", num),
            line("Поступления денег, млн ₽", "cash_in", mln, True),
            line("Возвраты денег, млн ₽", "cash_ret", mln, True),
            line("Выплаты дизайнерам, млн ₽", "designer", mln, True)]
    head = [("Показатель", "")] + [(f"{y}" + (f"<br><span class=thn>по {ctx.end:%d.%m}</span>" if y == Y and not (ctx.end.month == 12 and ctx.end.day == 31) else ""), "n") for y in ys]
    t = table(head, rows, cls="compact")

    srows = []
    for r in m["store_years"]:
        cells = "".join(f'<td class="n{" b" if y == Y else ""}">{mln(r[y])}</td>' for y in ys)
        srows.append(f"<tr><td>{e(r['name'])}</td>{cells}</tr>")
    st = table([("Подразделение", "")] + [(str(y), "n") for y in ys], srows, cls="compact")
    cash_note = ""
    if ctx.cash_min:
        cash_note = (f"* Поступления денег, возвраты денег и выплаты дизайнерам есть в базе с {ctx.cash_min:%d.%m.%Y}; "
                     "за годы, где данных меньше 12 месяцев, сумма неполная.")
    return f"""
    <section class="page">
      {section(f"Динамика {ys[0]}–{Y}", "Прошлые годы — полные, текущий — по последнюю дату данных")}
      <table class="two"><tr>
        <td style="width:64%">{t}</td>
        <td><div class="chart small">{charts.years_bars(m["years"], Y)}</div><div class="cap">Отгрузки по годам, млн ₽</div></td>
      </tr></table>
      {section("Отгрузки по месяцам", "млн ₽, линия на каждый год")}
      <div class="chart">{charts.years_lines(m["monthly_years"], Y)}</div>
      {section("Подразделения по годам", "Отгрузки, млн ₽")}
      {st}
      <p class="note">{e(cash_note)}</p>
    </section>"""


def returns_page(m: dict) -> str:
    ctx, cur = m["ctx"], m["cur"]
    Y = ctx.year
    rows = []
    for r in m["stores"]:
        if not (r["net_cur"] or r["cash_year"]):
            continue
        rows.append(f'<tr><td>{e(r["name"])}</td><td class="n">{share_txt(r["ret_share"])}</td>'
                    f'<td class="n">{mln(r["cash_ret"])}</td><td class="n">{mln(r["designer"])}</td>'
                    f'<td class="n">{share_txt(share(r["designer"], r["net_cur"]))}</td></tr>')
    foot = (f'<tr><td>Итого</td><td class="n">{share_txt(cur["ret_share"])}</td>'
            f'<td class="n">{mln(cur.get("cash_ret"))}</td><td class="n">{mln(cur.get("designer"))}</td>'
            f'<td class="n">{share_txt(share(cur.get("designer"), cur["net"]))}</td></tr>')
    t = table([("Подразделение", ""), ("Возвраты товара,<br>% от продаж", "n"), ("Возвраты денег,<br>млн ₽", "n"),
               ("Выплаты дизайнерам,<br>млн ₽", "n"), ("Выплаты дизайнерам,<br>% от отгрузок", "n")], rows, foot,
              cls="compact")
    method = f"""
      <ul class="method">
        <li><b>Отгрузки</b> — продажи по данным 1С за вычетом возвратов товара, по дате продажи.</li>
        <li><b>Заказов с отгрузкой</b> — заказы клиентов (по ссылке на заказ в 1С), по которым была продажа в периоде.
            <b>Средний чек</b> — отгрузки по этим заказам, делённые на их число; розница без заказа в чек не входит.</li>
        <li><b>Поступления денег</b> — оплаты от клиентов и розничная выручка по кассе, по дате операции и подразделению
            операции. <b>Возвраты денег</b> — возвраты оплаты клиентам и розничные возвраты.
            <b>Выплаты дизайнерам</b> — операции «Дизайнерское вознаграждение».</li>
        <li><b>Периоды.</b> {Y} год — с 01.01 по {ctx.end:%d.%m.%Y} (последняя дата загруженных продаж); прошлые годы —
            полные. После загрузки новых данных отчёт пересчитывается автоматически.</li>
        <li><b>Категории</b> — по нашему дереву категорий; <b>бренды</b> — по производителю в карточке товара.</li>
      </ul>"""
    return f"""
    <section class="page">
      {section("Возвраты и выплаты дизайнерам", f"{Y} год по подразделениям")}
      {t}
      {section("Методика")}
      {method}
      <p class="generated">Сформировано {datetime.now():%d.%m.%Y %H:%M}</p>
    </section>"""


def render_html(m: dict) -> str:
    ctx = m["ctx"]
    css = (BASE / "report.css").read_text(encoding="utf-8")
    footer = f"{C.REPORT_TITLE} {ctx.year} · по {ctx.end:%d.%m.%Y}"
    css = css.replace("__FOOTER__", footer)
    body = "".join([cover(m), year_vs_prev(m), stores_page(m), managers_page(m), categories_page(m),
                    dynamics_page(m), returns_page(m)])
    return (f'<!doctype html><html lang="ru"><head><meta charset="utf-8">'
            f'<title>{e(C.REPORT_TITLE)} {ctx.year}</title><style>{css}</style></head><body>{body}</body></html>')


def render_pdf(m: dict) -> bytes:
    from weasyprint import HTML

    return HTML(string=render_html(m), base_url=str(BASE)).write_pdf()
