"""Bounded snapshots for the two local demo profiles. Never run user-supplied SQL."""

import os
from collections import Counter, defaultdict
from contextlib import closing
from datetime import date
from decimal import Decimal
from threading import BoundedSemaphore
from types import MappingProxyType

from .postgres_client import DataUnavailable, _connect

# Caps are rejection thresholds, not SQL pagination or top-N filters.
_LIMIT = 2000
_READERS = BoundedSemaphore(4)
_QUERIES = MappingProxyType(
    {
        "customers": "SELECT customer_code, customer, city, order_count, sales_amount FROM erp_api.customers LIMIT %s",
        "orders": "SELECT order_no, ordered_on, customer_code, customer, state, amount FROM erp_api.orders LIMIT %s",
        "sales": "SELECT sold_on, order_no, customer_code, customer, amount FROM erp_api.sales LIMIT %s",
        "stock": "SELECT sku, product, warehouse, unit, on_hand, reserved FROM erp_api.stock LIMIT %s",
        "moves": "SELECT moved_on, kind, sku, product, qty, unit, origin, destination, document FROM erp_api.moves LIMIT %s",
    }
)


def source() -> str:
    name = os.getenv("ERP_SOURCE", "postgres")
    if name not in {"postgres", "odoo"}:
        raise DataUnavailable("Проверьте источник данных ERP.")
    return name


def _postgres() -> dict:
    data = {}
    with closing(_connect()) as conn:
        conn.set_session(readonly=True, isolation_level="REPEATABLE READ")
        with conn.cursor() as cursor:
            for name, sql in _QUERIES.items():
                cursor.execute(sql, (_LIMIT + 1,))
                rows = cursor.fetchall()
                if len(rows) > _LIMIT:
                    raise ValueError
                data[name] = [dict(row) for row in rows]
    return data


def _number(value):
    if type(value) not in (int, float, Decimal):
        raise ValueError
    number = Decimal(str(value))
    if not number.is_finite() or abs(number) > 10**10 or number.as_tuple().exponent < -6:
        raise ValueError
    return number


def _check(snapshot, odoo):
    """Reject malformed or partial totals instead of filling defaults or silently dropping rows."""
    if not isinstance(snapshot, dict) or set(snapshot) != set(_QUERIES):
        raise ValueError
    lines_total = 0
    for name, rows in snapshot.items():
        if not isinstance(rows, list) or len(rows) > _LIMIT:
            raise ValueError
        fields = _QUERIES[name][7:].split(" FROM ")[0].split(", ")
        for row in rows:
            for key in fields:
                item = row[key]
                if key in {"origin", "destination"} and item is None:
                    continue
                if key.endswith("_on"):
                    day = item if type(item) is date else date.fromisoformat(item)
                    row[key] = day.isoformat()
                elif key in {"order_count", "qty", "reserved", "on_hand", "amount", "sales_amount"}:
                    row[key] = _number(item)
                    if key in {"amount", "sales_amount"} and row[key] != row[key].quantize(Decimal(".01")):
                        raise ValueError
                elif not isinstance(item, str) or not item or not item.isprintable() or len(item) > 120:
                    raise ValueError
            if name == "orders" and row["state"] not in {"confirmed", "completed", "cancelled"}:
                raise ValueError
            if name == "moves" and row["kind"] not in {"receipt", "shipment", "transfer", "return"}:
                raise ValueError
            if name in {"stock", "moves"} and row["unit"] not in {"м", "шт"}:
                raise ValueError
            if odoo:
                record = row["record"]
                if (
                    set(record) != {"model", "id", "name", "url"}
                    or type(record["id"]) is not int
                    or record["id"] <= 0
                ):
                    raise ValueError
                if not all(
                    isinstance(record[k], str) and 0 < len(record[k]) <= 320
                    for k in ("name", "model", "url")
                ):
                    raise ValueError
            if "lines" in row:
                lines = row["lines"]
                lines_total += len(lines)
                if (
                    not lines
                    or lines_total > _LIMIT * 4
                    or len({line["sku"] for line in lines}) != len(lines)
                ):
                    raise ValueError
                for line in lines:
                    if line["unit"] not in {"м", "шт"} or not line["product"]:
                        raise ValueError
                    line["qty"] = _number(line["qty"])
                    line["amount"] = _number(line["amount"])
                if sum(line["amount"] for line in lines) != row["amount"]:
                    raise ValueError
    orders = {r["order_no"]: r for r in snapshot["orders"]}
    sales = {r["order_no"]: r for r in snapshot["sales"]}
    if len(orders) != len(snapshot["orders"]) or len(sales) != len(snapshot["sales"]):
        raise ValueError
    if set(sales) != {key for key, row in orders.items() if row["state"] == "completed"}:
        raise ValueError
    customers = {r["customer_code"]: r for r in snapshot["customers"]}
    if len(customers) != len(snapshot["customers"]):
        raise ValueError
    balances = defaultdict(Decimal)
    counts = Counter()
    for order in orders.values():
        code = order["customer_code"]
        if code not in customers or customers[code]["customer"] != order["customer"]:
            raise ValueError
        counts[code] += 1
        if order["state"] == "completed":
            balances[code] += order["amount"]
    for code, customer in customers.items():
        if customer["order_count"] != counts[code] or customer["sales_amount"] != balances[code]:
            raise ValueError
    if len({(r["sku"], r["warehouse"]) for r in snapshot["stock"]}) != len(snapshot["stock"]):
        raise ValueError
    for key, sale in sales.items():
        if any(sale[field] != orders[key][field] for field in ("amount", "customer_code", "customer")):
            raise ValueError
        if sale.get("lines") != orders[key].get("lines"):
            raise ValueError
        if sale["sold_on"] < orders[key]["ordered_on"]:
            raise ValueError
    return snapshot


def read_snapshot() -> dict[str, list[dict]]:
    """One bounded read per turn. Never fall back from Odoo to a different dataset."""
    if not _READERS.acquire(timeout=0.25):
        raise DataUnavailable("ERP занята. Повторите запрос позже.")
    try:
        use_odoo = source() == "odoo"
        if use_odoo:
            from .odoo_reader import read_snapshot as odoo_snapshot

            return _check(odoo_snapshot(), True)
        return _check(_postgres(), False)
    except Exception:
        # Keep low-level ERP/server diagnostics outside the public error surface.
        raise DataUnavailable("Не удалось получить полный снимок ERP.") from None
    finally:
        _READERS.release()
