"""A single, fixed, authenticated projection for the private demo database."""

import hmac
import json
import logging
import re
import time
from collections import Counter, defaultdict
from pathlib import Path

from odoo import api, http
from odoo.http import request
from werkzeug.exceptions import Forbidden, ServiceUnavailable

DATA = Path("/var/lib/odoo")
ENDPOINT = "/erp-demo/snapshot-v1"
LOG = logging.getLogger(__name__)


def require(condition):
    if not condition:
        raise ValueError("Unsupported or incomplete ERP event")


def card(record, name):
    return {"model": record._name, "id": record.id, "name": name}


def authorize():
    web = request.httprequest
    tag = web.headers.get("X-ERP-Challenge", "")
    supplied = web.headers.get("X-ERP-Proof", "")
    if (
        web.host != "127.0.0.1:18069"
        or web.query_string
        or web.method != "GET"
        or web.headers.get("Origin")
        or web.headers.get("Cookie")
        or not re.fullmatch(r"[0-9]{10}:[a-f0-9]{32}", tag)
        or abs(int(tag[:10]) - time.time()) > 15
        or not re.fullmatch("[a-f0-9]{64}", supplied)
    ):
        raise Forbidden()
    key = (DATA / "reader.key").read_bytes()
    if not re.fullmatch(b"[a-f0-9]{64}", key):
        raise ServiceUnavailable()
    proof = hmac.new(key, f"GET {ENDPOINT}\n{tag}".encode(), "sha256").hexdigest()
    if not hmac.compare_digest(supplied, proof):
        raise Forbidden()
    return key, tag


def _check_reader(env):
    # Odoo has two administrative groups (Access Rights and Settings).
    if (
        env.su
        or env.is_admin()
        or env.is_system()
        or not env.user.active
        or not env.user.has_group("erp_analyst_reader.group_reader")
    ):
        raise Forbidden()


def _readable_for_both(rows, viewer, limit=2000):
    require(len(rows) <= limit)
    rows.check_access("read")
    rows.with_user(viewer).check_access("read")
    return rows


def snapshot(env):
    # No sudo, arbitrary ORM model, method, field, domain or SQL from a caller.
    _check_reader(env)
    viewer = env.ref("erp_analyst_reader.analyst_user")
    _check_reader(viewer.with_user(viewer).env)
    scope = json.loads((DATA / "scope.json").read_text())

    def records(name):
        ids = scope[name]
        require(0 < len(ids) <= 500 and len(set(ids)) == len(ids))
        items = _readable_for_both(env[name].browse(ids), viewer, limit=500)
        require(len(items.exists()) == len(ids))
        return items

    customers = records("res.partner")
    warehouses = records("stock.warehouse")
    products = records("product.product")
    orders = records("sale.order")
    quants = records("stock.quant")
    pickings = records("stock.picking")
    # Resolve relations with the service identity, then require access to
    # every touched row for both identities before calculating any totals.
    moves = _readable_for_both(pickings.move_ids, viewer)
    order_lines = _readable_for_both(orders.order_line, viewer)
    _readable_for_both(
        warehouses.lot_stock_id | quants.location_id | moves.location_id | moves.location_dest_id,
        viewer,
    )
    meter = env.ref("uom.product_uom_meter")
    piece = env.ref("uom.product_uom_unit")
    _readable_for_both(
        meter | piece | products.uom_id | moves.product_uom | order_lines.product_uom_id, viewer
    )
    _readable_for_both(orders.currency_id, viewer)
    units = {meter.id: "м", piece.id: "шт"}
    sites = {wh.lot_stock_id.id: wh.name for wh in warehouses}
    endpoints = {
        ("supplier", "internal"): "receipt",
        ("internal", "customer"): "shipment",
        ("internal", "internal"): "transfer",
        ("customer", "internal"): "return",
    }
    by_product = {
        p.id: {"sku": p.default_code, "product": p.name, "unit": units[p.uom_id.id]} for p in products
    }
    by_customer = {p.id: {"customer_code": p.ref, "customer": p.name} for p in customers}
    output = {"customers": [], "orders": [], "sales": [], "stock": [], "moves": []}
    deliveries = defaultdict(Counter)
    last_shipment = {}
    deltas = Counter()

    for picking in pickings:
        require(picking.company_id == env.company)
        if picking.state != "done":
            continue
        for move in picking.move_ids:
            if move.state == "cancel":
                continue
            require(move.state == "done" and move.product_id in products)
            require(move.product_uom == move.product_id.uom_id)
            source, target = move.location_id, move.location_dest_id
            kind = endpoints[(source.usage, target.usage)]
            src = sites[source.id] if source.usage == "internal" else None
            dst = sites[target.id] if target.usage == "internal" else None
            moved = picking.date_done.date().isoformat()
            product = by_product[move.product_id.id]
            qty = move.quantity
            require(qty > 0 and src != dst)
            if src:
                deltas[product["sku"], src] -= qty
            if dst:
                deltas[product["sku"], dst] += qty
            number = None
            if kind in {"shipment", "return"}:
                outbound = move if kind == "shipment" else move.origin_returned_move_id
                require(outbound in moves)
                sale_line = outbound.sale_line_id
                require(sale_line in order_lines)
                order = sale_line.order_id
                require(order in orders)
                number = order.name
                if kind == "shipment":
                    deliveries[order.id][move.product_id.id] += qty
                    last_shipment[order.id] = max(last_shipment.get(order.id, moved), moved)
            output["moves"].append(
                {
                    "moved_on": moved,
                    "kind": kind,
                    **product,
                    "qty": qty,
                    "origin": src,
                    "destination": dst,
                    "document": picking.name,
                    "order_no": number,
                    "record": card(picking, picking.name),
                }
            )

    order_count = Counter()
    sold = Counter()
    for order in orders:
        require(order.currency_id.name == "RUB" and order.company_id == env.company)
        identity = by_customer[order.partner_id.id]
        require(order.state in {"sale", "cancel"})
        lines = []
        demand = Counter()
        for line in order.order_line:
            if line.display_type:
                continue
            require(line.product_id in products)
            pid = line.product_id.id
            require(line.product_uom_id == line.product_id.uom_id and pid not in demand)
            demand[pid] = line.product_uom_qty
            lines.append({**by_product[pid], "qty": line.product_uom_qty, "amount": line.price_total})
        require(
            lines and order.currency_id.is_zero(sum(line["amount"] for line in lines) - order.amount_total)
        )
        require(not (deliveries[order.id] - demand))
        complete = demand == deliveries[order.id]
        require(order.state != "cancel" or not deliveries[order.id])
        state = "cancelled" if order.state == "cancel" else ("completed" if complete else "confirmed")
        common = {
            "order_no": order.name,
            **identity,
            "amount": order.amount_total,
            "lines": lines,
            "record": card(order, order.name),
        }
        placed = order.date_order.date().isoformat()
        output["orders"].append({**common, "ordered_on": placed, "state": state})
        order_count[order.partner_id.id] += 1
        if complete:
            require(last_shipment[order.id] >= placed)
            output["sales"].append({**common, "sold_on": last_shipment[order.id]})
            sold[order.partner_id.id] += order.amount_total

    for customer in customers:
        output["customers"].append(
            {
                **by_customer[customer.id],
                "city": customer.city,
                "order_count": order_count[customer.id],
                "sales_amount": sold[customer.id],
                "record": card(customer, customer.name),
            }
        )

    for quant in quants:
        product = by_product[quant.product_id.id]
        warehouse = sites[quant.location_id.id]
        require(quant.company_id == env.company and 0 <= quant.reserved_quantity <= quant.quantity)
        require(quant.quantity == deltas.pop((product["sku"], warehouse)))
        output["stock"].append(
            {
                **product,
                "warehouse": warehouse,
                "on_hand": quant.quantity,
                "reserved": quant.reserved_quantity,
                "record": card(quant, f"{product['sku']} · {warehouse}"),
            }
        )
    require(not deltas)
    return output


class Reader(http.Controller):
    @http.route("/erp-demo/ready", type="http", auth="public", methods=["GET"], save_session=False)
    def ready(self):
        if request.env.cr.dbname != "erp_analyst19" or not (DATA / "erp_ready").exists():
            raise ServiceUnavailable()
        return request.make_json_response({"status": "pass"}, headers=[("Cache-Control", "no-store")])

    @http.route(ENDPOINT, type="http", auth="public", methods=["GET"], save_session=False)
    def report(self):
        key, tag = authorize()
        if request.env.cr.dbname != "erp_analyst19":
            raise Forbidden()
        try:
            uid = request.env.ref("erp_analyst_reader.snapshot_user").id
            # One fresh PostgreSQL read-only transaction, even without an Odoo
            # read replica. Static transaction controls only; data via ORM.
            with request.env.registry.cursor() as cr:
                cr.execute("SET TRANSACTION READ ONLY")
                cr.execute("SET LOCAL statement_timeout = '2s'")
                cr.execute("SET LOCAL lock_timeout = '500ms'")
                env = api.Environment(cr, uid, {"lang": "en_US", "tz": "UTC"})
                body = json.dumps(snapshot(env), ensure_ascii=False, allow_nan=False).encode()
            proof = hmac.new(key, b"RESPONSE\n" + tag.encode() + b"\n" + body, "sha256").hexdigest()
            return request.make_response(
                body,
                headers=[
                    ("Content-Type", "application/json"),
                    ("Cache-Control", "no-store"),
                    ("X-ERP-Response", proof),
                ],
            )
        except Exception as exc:
            LOG.warning("Demo read unavailable: %s", type(exc).__name__)
            raise ServiceUnavailable() from None
