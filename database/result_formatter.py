"""Deterministic Russian summaries. Never pass financial values through float."""

from collections import Counter
from decimal import Decimal

_STATES = {"completed": "Выполнен", "confirmed": "Подтверждён", "cancelled": "Отменён"}
_KINDS = {"receipt": "Приход", "shipment": "Отгрузка", "transfer": "Перемещение"}


def _money(value: Decimal) -> str:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ValueError("Expected a finite decimal")
    if value == value.to_integral_value():
        return f"{int(value):,} ₽".replace(",", " ")
    return f"{value:,.2f} ₽".replace(",", " ").replace(".", ",")


def _plural(n: int, one: str, few: str, many: str) -> str:
    if 11 <= n % 100 <= 14:
        return many
    if n % 10 == 1:
        return one
    return few if 2 <= n % 10 <= 4 else many


def _customers(data):
    rows = [
        [r["customer_code"], r["customer"], r["city"], str(r["order_count"]), _money(r["sales_amount"])]
        for r in data
    ]
    if len(rows) == 1:
        _, customer, city, count, amount = rows[0]
        return f"{customer}, {city}. Заказов: {count}. Продажи: {amount}.", rows
    active = sum(r["order_count"] > 0 for r in data)
    return f"Клиентов: {len(rows)}. С заказами: {active}.", rows


def _orders(data):
    rows = [
        [
            r["order_no"],
            r["ordered_on"].strftime("%d.%m.%Y"),
            r["customer"],
            _STATES[r["state"]],
            _money(r["amount"]),
        ]
        for r in data
    ]
    if len(rows) == 1:
        code, _, customer, state, amount = rows[0]
        return f"{code} · {customer}: {state.lower()}, {amount}.", rows
    included = [r for r in data if r["state"] != "cancelled"]
    total = _money(sum((r["amount"] for r in included), Decimal(0)))
    if len(included) != len(rows):
        return f"Заказов: {len(rows)}. Сумма без отменённых: {total}.", rows
    prefix = f"{data[0]['customer']}: " if len({r["customer"] for r in data}) == 1 else ""
    noun = _plural(len(rows), "заказ", "заказа", "заказов")
    return f"{prefix}{len(rows)} {noun} на {total}.", rows


def _sales(data):
    rows = [
        [r["sold_on"].strftime("%d.%m.%Y"), r["order_no"], r["customer"], _money(r["amount"])] for r in data
    ]
    prefix = f"{data[0]['customer']}: " if len({r["customer"] for r in data}) == 1 else ""
    total = _money(sum(r["amount"] for r in data))
    noun = _plural(len(rows), "продажа", "продажи", "продаж")
    return f"{prefix}{len(rows)} {noun} на {total}.", rows


def _stock(data):
    rows = []
    for r in data:
        physical, held, unit = r["on_hand"], r["reserved"], r["unit"]
        rows.append(
            [
                r["sku"],
                r["product"],
                r["warehouse"],
                f"{physical} {unit}",
                f"{held} {unit}",
                f"{physical - held} {unit}",
            ]
        )
    if len({(r["sku"], r["unit"]) for r in data}) == 1:
        name, unit = data[0]["product"], data[0]["unit"]
        physical = sum(r["on_hand"] for r in data)
        held = sum(r["reserved"] for r in data)
        return (
            f"{name}: на складе {physical} {unit}, в резерве {held} {unit}, доступно {physical - held} {unit}.",
            rows,
        )
    products = len({r["sku"] for r in data})
    sites = len({r["warehouse"] for r in data})
    return f"Товаров: {products}. Складов: {sites}. Остатки приведены отдельно по каждому складу.", rows


def _moves(data):
    rows = [
        [
            r["moved_on"].strftime("%d.%m.%Y"),
            _KINDS[r["kind"]],
            r["product"],
            f"{r['qty']} {r['unit']}",
            r["origin"] or "Поставщик",
            r["destination"] or "Клиент",
            r["document"],
        ]
        for r in data
    ]
    if len({(r["sku"], r["unit"]) for r in data}) == 1:
        name, unit = data[0]["product"], data[0]["unit"]
        amounts = Counter()
        for r in data:
            amounts[r["kind"]] += r["qty"]
        parts = [
            f"{label.lower()} {amounts[kind]} {unit}" for kind, label in _KINDS.items() if amounts[kind]
        ]
        return f"{name}: {', '.join(parts)}.", rows
    counts = Counter(r["kind"] for r in data)
    return (
        f"Движений: {len(rows)}. Приходов: {counts['receipt']}, отгрузок: {counts['shipment']}, "
        f"перемещений: {counts['transfer']}.",
        rows,
    )


_FORMATTERS = {
    "customers": _customers,
    "orders": _orders,
    "sales": _sales,
    "stock": _stock,
    "moves": _moves,
}


def render(intent: str, data: list, more: bool) -> tuple[str, list[list[str]]]:
    if not data:
        return "Записей не найдено. Проверьте полное название или код.", []
    summary, rows = _FORMATTERS[intent](data)
    if any(not isinstance(cell, str) or len(cell) > 120 for row in rows for cell in row):
        raise ValueError("Unexpected report cell")
    if more:
        summary = f"Показаны только первые {len(rows)} строк. Уточните фильтр."
    return summary, rows
