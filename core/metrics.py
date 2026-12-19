"""Deterministic reporting over one validated snapshot. No SQL or LLM at this layer."""

import operator
from collections import defaultdict
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal

from database import DataUnavailable
from database.snapshot import read_snapshot, source

from .metrics_query import (
    ANCHORS,
    DATES,
    PENDING_SCOPE,
    PRODUCT,
    TIME,
    Clarify,
    Plan,
    normalize_message,
    plan_query,
    preliminary,
)

NAMES = {
    "activity": "Активность",
    "reservation": "Резерв",
    "customer": "Клиент",
    "customer_code": "Код клиента",
    "city": "Город",
    "order_no": "Заказ",
    "product": "Товар",
    "sku": "Артикул",
    "warehouse": "Склад",
    "unit": "Ед. изм.",
    "state": "Статус",
    "kind": "Операция",
    "origin": "Откуда",
    "destination": "Куда",
    "document": "Документ",
    "available": "Доступно",
    "reserved": "В резерве",
    "on_hand": "На складе",
    "orders": "Заказы",
    "sales": "Продажи",
    "customers": "Клиенты",
    "moves": "Движения",
    "combined": "Заказы и продажи",
    "stock": "Остатки",
    "amount": "Сумма",
    "count": "Количество",
    "average": "Средний чек",
    "qty": "Объём движения",
    "documents": "Документы",
}
STATES = {
    "completed": "Выполнен",
    "confirmed": "Подтверждён",
    "cancelled": "Отменён",
    "active": "Без отменённых",
}
KINDS = {"receipt": "Поступление", "shipment": "Отгрузка", "transfer": "Перемещение", "return": "Возврат"}
GROUPS = {
    "month": "по месяцам",
    "day": "по дням",
    "quarter": "по кварталам",
    "year": "по годам",
    "state": "по статусам",
    "product": "по товарам",
    "warehouse": "по складам",
    "customer": "по клиентам",
    "kind": "по операциям",
    "city": "по городам",
    "detail": "",
}
DEFINITIONS = {
    "sales": "По дате полной отгрузки. Сумма до вычета возвратов, не оплата и не бухгалтерская выручка.",
    "orders": "По дате заказа. Число включает все выбранные статусы, сумма и среднее исключают отмены.",
    "stock": "Доступно = физический остаток − резерв. Текущий снимок, без прогнозных поступлений.",
    "moves": "Проведённые операции по дате движения. Число документов без дублей. Объём по направлениям, не баланс.",
    "customers": "Справочник, включая клиентов без операций. Заказы всех статусов; продажи по полной отгрузке.",
    "combined": "Заказы без отмен по дате заказа минус продажи по дате полной отгрузки до вычета возвратов.",
}
OPS = {">": operator.gt, ">=": operator.ge, "<": operator.lt, "<=": operator.le}
EXAMPLES = ["Продажи по месяцам", "Заказы по клиентам", "Доступный остаток по товарам"]
GUIDANCE = {
    "clarify": "Уточните один отчёт и условия отбора. Можно указать клиента, товар, период или группировку.",
    "unsupported": "Доступны только отчёты для чтения и поиск в базе знаний.",
    "docs": "",
}
_LIMIT = 500


def _simple(route, response=""):
    return {
        "route": route,
        "status": "ok" if route == "docs" else route,
        "response": response or GUIDANCE[route],
        "suggestions": list(EXAMPLES),
        "columns": [],
        "rows": [],
        "analysis": None,
    }, {PENDING_SCOPE: True} if route == "clarify" else {}


def _raw(value):
    if isinstance(value, Decimal):
        if abs(value) >= 10**14:
            raise DataUnavailable("Показатель выходит за пределы точного представления.")
        return int(value) if value == int(value) else float(value)
    return value


def _fmt(value):
    if value is None:
        return "—"
    if isinstance(value, (Decimal, int, float)):
        parts = format(Decimal(str(value)), ",f").split(".")
        decimal = parts[1].rstrip("0") if len(parts) > 1 else ""
        return parts[0].replace(",", " ") + ("," + decimal if decimal else "")
    return value


def _point(label, value, unit):
    return {"label": label, "value": _raw(value), "unit": unit}


def _sum(rows, field):
    return sum((Decimal(str(r[field])) for r in rows), Decimal(0))


def _label(field, value):
    if field == "state":
        return STATES[value]
    if field == "kind":
        return KINDS[value]
    return value


def _periods(plan):
    if plan.topic == "stock":
        return "Текущий снимок"
    return " / ".join(p.label for p in plan.periods) or "Весь доступный период"


class Report:
    """One typed result, including many-to-many links from rows to ERP records."""

    def __init__(self, plan, profile):
        self.plan = plan
        self.title = f"{NAMES[plan.topic]} {GROUPS[plan.group]}".strip()
        self.definition = DEFINITIONS[plan.topic]
        self.currency = "RUB" if plan.topic in {"sales", "orders", "combined", "customers"} else None
        self.period = _periods(plan)
        self.filters = [f"{NAMES[k]}: {_label(k, v)}" for k, v in plan.filters.items()]
        if plan.threshold:
            self.filters.append(f"Сумма {plan.threshold[0]} {plan.threshold[1]} ₽")
        if plan.top:
            self.filters.append(f"Топ-{plan.top} · по убыванию")
        if plan.relative:
            self.filters.append(f"Дата демо: {ANCHORS[profile]:%d.%m.%Y}")
        self.unit = None
        self.columns = []
        self.rows = []
        self.row_sources = []
        self.records = []
        self.index = {}
        self.kpis = []
        self.chart = None
        self.status = "ok"
        self.response = ""
        self.suggestions = list(EXAMPLES)
        self.retrieved = datetime.now(UTC).isoformat(timespec="seconds")

    def add(self, values, evidence):
        if len(values) != len(self.columns):
            raise DataUnavailable("Структура отчёта изменилась.")
        if len(self.rows) >= _LIMIT:
            raise Clarify("Более 500 строк. Уточните фильтр или выберите группировку: итоги не обрезаны.")
        self.rows.append(values)
        indices = []
        for row in evidence:
            record = row.get("record")
            if record:
                key = (record["model"], record["id"])
                if key not in self.index:
                    if len(self.records) >= 1000:
                        raise Clarify("Слишком много первичных документов. Ограничьте период.")
                    self.index[key] = len(self.records)
                    self.records.append(record)
                indices.append(self.index[key])
        self.row_sources.append(list(dict.fromkeys(indices)))

    def graph(self, kind, pairs, unit):
        if 2 <= len(pairs) <= 48 and all(v is not None for _, v in pairs):
            self.chart = {"kind": kind, "points": [_point(str(k), v, unit) for k, v in pairs]}

    def result(self):
        plan = self.plan
        if not self.rows:
            self.status = "empty"
            self.response = (
                self.response
                or "По этим условиям данных нет. Отсутствие записей не означает нулевую сумму."
            )
            self.kpis = []
            self.chart = None
        if (plan.filters.get("customer") or plan.filters.get("product")) and not (
            plan.mode == "largest" or (plan.top == 1 and plan.group == "detail")
        ):
            self.response = f"{plan.filters.get('customer') or plan.filters['product']}: {self.response}"
        analysis = {
            "title": self.title,
            "definition": self.definition,
            "period": self.period,
            "filters": self.filters,
            "currency": self.currency,
            "unit": self.unit,
            "truncated": False,
            "retrieved_at": self.retrieved,
            "kpis": self.kpis,
            "chart": self.chart,
            "records": self.records,
            "row_sources": self.row_sources,
            "values": [[_raw(v) for v in row] for row in self.rows],
        }
        return {
            "route": "compare" if plan.mode != "report" else plan.topic,
            "status": self.status,
            "columns": self.columns,
            "rows": [[_fmt(v) for v in row] for row in self.rows],
            "analysis": analysis,
            "response": self.response,
            "suggestions": self.suggestions,
        }


def _matches(row, filters):
    for key, value in filters.items():
        if key == "activity":
            if row["order_count"] != 0:
                return False
        elif key == "reservation":
            if (row["reserved"] > 0) != (value == "Есть резерв"):
                return False
        elif key == "warehouse" and "warehouse" not in row:
            if value not in (row["origin"], row["destination"]):
                return False
        elif key == "state" and value == "active":
            if row["state"] == "cancelled":
                return False
        elif normalize_message(str(row.get(key) or "")) != normalize_message(value):
            return False
    return True


def _select(plan, data, topic, period=None):
    """Filter on the measure's own date. Explode product lines only for an explicit SKU dimension."""
    cities = {c["customer_code"]: c["city"] for c in data["customers"]}
    candidates = []
    for item in data[topic]:
        if period and not period.contains(item[DATES[topic]]):
            continue
        row = dict(item)
        if topic in {"sales", "orders"}:
            row["city"] = cities[row["customer_code"]]
            if PRODUCT & plan.filters.keys() or plan.group == "product":
                if not row.get("lines"):
                    raise Clarify("Разрез по товарам требует строк документов в Odoo.")
                candidates.extend({**row, **line} for line in row["lines"])
                continue
        if topic == "stock":
            row["available"] = row["on_hand"] - row["reserved"]
        if topic == "moves" and row["kind"] == "shipment":
            row.setdefault("order_no", row["document"])
        candidates.append(row)
    rows = [r for r in candidates if _matches(r, plan.filters)]
    if plan.threshold:
        op, value = plan.threshold
        rows = [r for r in rows if OPS[op](r["amount"], Decimal(value))]
    return rows


def _time_label(stamp, level):
    if level == "quarter":
        return f"{stamp[:4]}-Q{1 + (int(stamp[5:7]) - 1) // 3}"
    return stamp[: {"day": 10, "month": 7, "year": 4}[level]]


def _groups(rows, key):
    groups = defaultdict(list)
    for row in rows:
        groups[key(row)].append(row)
    return sorted(groups.items())


def _totals(rows):
    eligible = [r for r in rows if r.get("state") != "cancelled"]
    count = len({r["order_no"] for r in rows})
    denominator = len({r["order_no"] for r in eligible})
    amount = _sum(eligible, "amount") if denominator else None
    average = (
        (amount / denominator).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) if denominator else None
    )
    return {
        "amount": amount,
        "count": count if count else None,
        "average": average,
        "eligible": denominator,
    }


def _money_units(measure):
    return "шт" if measure == "count" else "₽"


def _financial(out, rows):
    plan = out.plan
    topic, level, metric = plan.topic, plan.group, plan.metric
    key = DATES[topic]
    price = topic == "sales"
    main = "Продажи" if price else "Сумма без отмен"
    cancellation = not price and plan.filters.get("state") == "cancelled"
    if cancellation:
        out.definition += " Дата отмены не хранится в отчёте; фильтр применяется к дате заказа."
    columns = ["Заказ", "Дата отгрузки" if price else "Дата заказа", "Клиент"]
    if not price:
        columns += ["Статус", "По документу, ₽"]
    if metric != "amount":
        out.title = f"{NAMES[metric]} · {out.title.lower()}"
    if level == "product" or plan.filters.keys() & PRODUCT:
        out.definition += " Суммы по строкам товара. Внутри группы заказы считаются без дублей, между товарами числа заказов не складываются."
    if plan.top:
        out.definition += " Итог по выбранному рейтингу, не по всем данным."
    out.suggestions = (
        ["А за предыдущий период?", "Сравни с предыдущим периодом", "А по клиентам?"]
        if plan.periods and not plan.top
        else ["А по дням?", "А по клиентам?", "Открой самый крупный заказ"]
    )
    if level == "detail":
        out.columns = columns + [main + ", ₽"]
        if plan.top:
            if metric != "amount":
                raise Clarify("Для рейтинга документов выберите сумму.")
            rows = sorted(
                (r for r in rows if r.get("state") != "cancelled"),
                key=lambda r: (-r["amount"], r["order_no"]),
            )[: plan.top]
        else:
            rows = sorted(rows, key=lambda r: (r[key], r["order_no"]))
        for row in rows:
            values = [row["order_no"], row[key], row["customer"]]
            if not price:
                values.extend((STATES[row["state"]], row["amount"]))
            out.add(values + [row["amount"] if row.get("state") != "cancelled" else None], [row])
        if not plan.top:
            daily = [(day, _totals(part)[metric]) for day, part in _groups(rows, lambda r: r[key])]
            out.graph("line", daily, _money_units(metric))
            if out.chart:
                out.definition += " График по датам с операциями."
    else:

        def dim(row):
            return _time_label(row[key], level) if level in TIME else _label(level, row[level])

        out.columns = [
            "Период" if level in TIME else NAMES[level],
            "Заказов",
            main + ", ₽",
            "Средний чек, ₽",
        ]
        grouped = [(label, part, _totals(part)) for label, part in _groups(rows, dim)]
        if plan.top:
            grouped = sorted(
                (item for item in grouped if item[2][metric] is not None),
                key=lambda item: (-item[2][metric], item[0]),
            )[: plan.top]
            rows = [r for _, part, _ in grouped for r in part]
        pairs = []
        for label, part, stats in grouped:
            out.add([label, stats["count"], stats["amount"], stats["average"]], part)
            pairs.append((label, stats[metric]))
        out.graph("line" if level in TIME else "bar", pairs, _money_units(metric))
    if not rows:
        return
    totals = _totals(rows)
    labels = {"amount": main, "count": "Продаж" if price else "Заказов", "average": "Средний чек"}
    for measure in dict.fromkeys((metric, "amount", "count", "average")):
        if totals[measure] is not None:
            out.kpis.append(_point(labels[measure], totals[measure], _money_units(measure)))
    out.response = " · ".join(f"{p['label']}: {_fmt(p['value'])} {p['unit']}" for p in out.kpis) + "."
    if cancellation and plan.periods:
        out.response += " Период относится к дате оформления. Дата отмены недоступна."
    if totals["count"] > totals["eligible"]:
        out.response += f" Отменено: {totals['count'] - totals['eligible']}. Их суммы исключены."
    if level in {"customer", "product", "city"} and out.chart and metric == "amount":
        best = max(out.chart["points"], key=lambda p: p["value"])
        if sum(p["value"] == best["value"] for p in out.chart["points"]) == 1:
            out.response += f" Максимум: {best['label']} ({_fmt(best['value'])} ₽)."
    if plan.top == 1:
        best = f"{rows[0]['order_no']} · {rows[0]['customer']}" if level == "detail" else out.rows[0][0]
        out.response = f"{best}. {out.response}"


def _compare(out, data):
    plan = out.plan
    topic, metric = plan.topic, plan.metric
    amounts = []
    evidence = []
    unit = _money_units(metric)
    out.title = f"{NAMES[topic]} · {NAMES[metric].lower()} за два периода"
    out.definition += " Изменение = более поздний период минус ранний."
    out.columns = ["Период", NAMES[metric] + ", " + unit]
    for period in plan.periods:
        records = _select(plan, data, topic, period)
        amounts.append(_totals(records)[metric])
        evidence.append(records)
    for i, period in enumerate(plan.periods):
        if amounts[i] is not None:
            out.kpis.append(_point("Ранее" if i == 0 else "Позже", amounts[i], unit))
    earlier, later = (period.label for period in plan.periods)
    if None in amounts:
        out.response = f"Сравниваю {earlier} и {later}. Для одного или обоих периодов нет данных по показателю. Изменение не рассчитано."
        out.status = "empty"
        if out.kpis:
            for i, period in enumerate(plan.periods):
                out.add([period.label, amounts[i]], evidence[i])
        return
    base, current = amounts
    delta = current - base
    out.kpis.append(_point("Изменение", delta, unit))
    change = ""
    if base != 0:
        pct = (Decimal(delta) * 100 / base).quantize(Decimal(".01"), rounding=ROUND_HALF_UP)
        change = f" ({_fmt(pct)} %)"
        out.kpis.append(_point("Темп изменения", pct, "%"))
    out.response = (
        f"Ранее ({earlier}): {_fmt(base)} {unit}. Позже ({later}): {_fmt(current)} {unit}. "
        f"Изменение: {_fmt(delta)} {unit}{change}."
    )
    if plan.mode == "compare":
        for i, period in enumerate(plan.periods):
            out.add([period.label, amounts[i]], evidence[i])
        out.graph("bar", [(p.label, amounts[i]) for i, p in enumerate(plan.periods)], unit)
        if metric == "amount":
            out.suggestions = [
                "Какие заказы повлияли на изменение показателя?",
                "Открой самый крупный заказ",
            ]
        return
    # Fact attribution, not a causal model. Distinct non-overlapping order populations.
    contributions = [
        (row, i) for i, entries in enumerate(evidence) for row in entries if row.get("state") != "cancelled"
    ]
    contributions.sort(key=lambda pair: (-pair[0]["amount"], pair[0]["order_no"]))
    out.title = "Вклад заказов в изменение суммы"
    out.columns = ["Заказ", "Клиент", "Дата", "Период", "Сумма, ₽", "Вклад, ₽"]
    out.definition += " Суммы раннего периода входят со знаком минус, позднего со знаком плюс."
    out.response += (
        " Это арифметический вклад заказов. Причину изменения спроса по этим данным установить нельзя."
    )
    if plan.mode == "largest":
        contributions = contributions[:1]
        largest = contributions[0][0]
        out.title = "Крупнейший заказ за два периода"
        out.response = f"{largest['order_no']} · {largest['customer']} · {_fmt(largest['amount'])} ₽."
        out.kpis = [_point("Сумма заказа", largest["amount"], "₽")]
        out.filters.append("Максимум по сумме, при равенстве по номеру")
    for row, i in contributions:
        out.add(
            [
                row["order_no"],
                row["customer"],
                row[DATES[topic]],
                plan.periods[i].label,
                row["amount"],
                row["amount"] if i else -row["amount"],
            ],
            [row],
        )
    out.suggestions = ["Открой самый крупный заказ"] if plan.mode == "drivers" else list(EXAMPLES)


def _combined(out, data):
    period = out.plan.periods[0] if out.plan.periods else None
    orders = {
        r["order_no"]: r for r in _select(out.plan, data, "orders", period) if r["state"] != "cancelled"
    }
    sales = {r["order_no"]: r for r in _select(out.plan, data, "sales", period)}
    out.columns = ["Заказ", "Клиент", "Заказы, ₽", "Продажи, ₽", "Разница, ₽", "В расчёте"]
    reasons = defaultdict(int)
    for key in sorted(orders.keys() | sales.keys()):
        order, sale = orders.get(key), sales.get(key)
        o = order["amount"] if order else None
        s = sale["amount"] if sale else None
        if not order:
            reason = "Заказ оформлен раньше"
        elif not sale:
            reason = "Отгружен позже" if order["state"] == "completed" else "Нет полной отгрузки"
        else:
            reason = "Обе суммы"
        delta = (o or 0) - (s or 0)
        reasons[reason] += delta
        out.add([key, (order or sale)["customer"], o, s, delta, reason], [r for r in (order, sale) if r])
    if not orders and not sales:
        return
    if orders:
        total = _sum(orders.values(), "amount")
        out.kpis.append(_point("Заказы без отмен", total, "₽"))
    if sales:
        sold = _sum(sales.values(), "amount")
        out.kpis.append(_point("Продажи", sold, "₽"))
    if not orders or not sales:
        out.status = "empty"
        out.response = "В одной выборке нет документов. Общую разницу не рассчитываю."
        return
    out.kpis.append(_point("Разница", total - sold, "₽"))
    # Table shows the individual constituents, not the two chart totals.
    out.graph("bar", [("Заказы", total), ("Продажи", sold)], "₽")
    explanation = "; ".join(f"{key}: {_fmt(value)} ₽" for key, value in reasons.items() if value)
    out.response = (
        f"Заказы без отмен: {_fmt(total)} ₽. Продажи: {_fmt(sold)} ₽. Разница: {_fmt(total - sold)} ₽."
    )
    if explanation:
        out.response += " " + explanation + "."
    out.suggestions = ["А заказы по клиентам?", "А продажи по клиентам?"]


def _stock(out, rows):
    plan = out.plan
    fields = ("on_hand", "reserved", "available")
    out.title = f"{NAMES[plan.metric]} {GROUPS[plan.group]}".strip()
    out.columns = ["Артикул", "Товар", "Склад"] if plan.group == "detail" else [NAMES[plan.group]]
    out.columns += ["Ед. изм.", "На складе", "Резерв", "Доступно"]
    out.suggestions = ["А для Кабеля?", "А по складам?", "А по товарам?"]
    if not rows:
        return
    by_unit = _groups(rows, lambda r: r["unit"])
    if len(by_unit) == 1:
        out.unit = by_unit[0][0]
    else:
        out.definition += " Метры и штуки показаны раздельно."
    for unit, part in by_unit:
        for metric in dict.fromkeys((plan.metric, *fields)):
            out.kpis.append(_point(NAMES[metric], _sum(part, metric), unit))
    out.response = " · ".join(f"{k['label']}: {_fmt(k['value'])} {k['unit']}" for k in out.kpis) + "."

    def dim(r):
        if plan.group == "detail":
            return r["sku"], r["product"], r["warehouse"], r["unit"]
        return r[plan.group], r["unit"]

    points = []
    for key, part in _groups(rows, dim):
        out.add([*key, *[_sum(part, field) for field in fields]], part)
        label = " · ".join(key[1:3]) if plan.group == "detail" else key[0]
        points.append((label, _sum(part, plan.metric)))
    if out.unit:
        out.graph("bar", points, out.unit)


def _customers(out, rows):
    out.columns = ["Код", "Клиент", "Город", "Заказов", "Продажи, ₽"]
    if rows:
        out.kpis = [
            _point("Клиентов", len(rows), "шт"),
            _point("Заказов", _sum(rows, "order_count"), "шт"),
            _point("Продажи", _sum(rows, "sales_amount"), "₽"),
        ]
        out.response = f"Клиентов: {len(rows)}. Без заказов: {sum(r['order_count'] == 0 for r in rows)}."
    if out.plan.group == "city":
        out.columns = ["Город", "Клиентов", "Заказов", "Продажи, ₽"]
        points = []
        for city, part in _groups(rows, lambda r: r["city"]):
            out.add([city, len(part), _sum(part, "order_count"), _sum(part, "sales_amount")], part)
            points.append((city, len(part)))
        if len({v for _, v in points}) > 1:
            out.graph("bar", points, "шт")
    else:
        for row in sorted(rows, key=lambda r: r["customer_code"]):
            out.add(
                [row[key] for key in ("customer_code", "customer", "city", "order_count", "sales_amount")],
                [row],
            )
    out.suggestions = ["А продажи?", "А заказы?"]


def _moves(out, rows):
    plan = out.plan
    level = plan.group
    out.title = f"{NAMES[plan.metric]} · {out.title.lower()}"
    out.columns = (
        ["Дата", "Операция", "Артикул", "Товар", "Количество", "Ед. изм.", "Откуда", "Куда", "Документ"]
        if level == "detail"
        else ["Период" if level in TIME else NAMES[level], "Документов", "Количество", "Ед. изм."]
    )
    if not rows:
        return
    units = _groups(rows, lambda r: r["unit"])
    out.unit = units[0][0] if len(units) == 1 else None

    def count(part):
        return len({r["document"] for r in part})

    n = count(rows)
    out.kpis = [_point("Документов", n, "шт")]
    out.response = f"Документов: {n}. Строк движения: {len(rows)}."
    if len({r["kind"] for r in rows}) == 1:
        volume = [_point("Количество", _sum(part, "qty"), unit) for unit, part in units]
        out.kpis = volume + out.kpis if plan.metric == "qty" else out.kpis + volume
        out.response += " Количество: " + ", ".join(f"{_fmt(p['value'])} {p['unit']}" for p in volume) + "."
    elif plan.metric == "qty":
        raise Clarify("Для объёма выберите одну операцию: поступление, отгрузка, перемещение или возврат.")
    if level == "detail":
        for r in sorted(rows, key=lambda r: (r["moved_on"], r["document"], r["sku"])):
            out.add(
                [
                    r["moved_on"],
                    KINDS[r["kind"]],
                    r["sku"],
                    r["product"],
                    r["qty"],
                    r["unit"],
                    r["origin"],
                    r["destination"],
                    r["document"],
                ],
                [r],
            )
    else:
        out.definition += " Документ с несколькими товарами может встречаться в разных группах."

        def dim(row):
            if level == "warehouse":
                return row["origin"] if row["kind"] == "shipment" else row["destination"]
            return _time_label(row["moved_on"], level) if level in TIME else _label(level, row[level])

        pairs = []
        for label, part in _groups(rows, dim):
            same_kind = len({r["kind"] for r in part}) == 1
            single_unit = len({r["unit"] for r in part}) == 1
            qty = _sum(part, "qty") if same_kind and single_unit else None
            out.add([label, count(part), qty, part[0]["unit"] if qty is not None else None], part)
            pairs.append((label, qty if plan.metric == "qty" else count(part)))
        if plan.metric == "documents" or out.unit:
            out.graph(
                "line" if level in TIME else "bar", pairs, "шт" if plan.metric == "documents" else out.unit
            )
    out.suggestions = ["А по дням?", "А по товарам?"]


def evaluate(plan: Plan, data: dict, profile: str) -> dict:
    plan.validate(profile)
    out = Report(plan, profile)
    if plan.mode != "report":
        _compare(out, data)
    elif plan.topic == "combined":
        _combined(out, data)
    else:
        period = plan.periods[0] if plan.periods else None
        rows = _select(plan, data, plan.topic, period)
        dispatch = {
            "customers": _customers,
            "orders": _financial,
            "sales": _financial,
            "stock": _stock,
            "moves": _moves,
        }
        dispatch[plan.topic](out, rows)
    return out.result()


def answer(message: str, history: list[dict]) -> tuple[dict, dict]:
    """History consists only of prior server-generated context dictionaries for this session."""
    text = normalize_message(message)
    route = preliminary(text)
    if route:
        return _simple(route)
    profile = source()
    try:
        try:
            plan = plan_query(text, history, profile)
        except (ValueError, OverflowError):
            raise Clarify("Проверьте даты и границы периода, например «Продажи за март 2026».") from None
        result = evaluate(plan, read_snapshot(), profile)
        return result, plan.state(profile)
    except Clarify as exc:
        return _simple("clarify", str(exc))
    except (TypeError, KeyError, AttributeError, ArithmeticError, ValueError):
        raise DataUnavailable("Проверьте структуру данных ERP.") from None
