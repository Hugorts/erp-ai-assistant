"""Read-only acceptance in the isolated container's Odoo shell; not an HTTP API."""

import json
from pathlib import Path
from unittest.mock import patch

from odoo import api
from odoo.addons.erp_analyst_reader.reader import snapshot
from odoo.exceptions import AccessError
from werkzeug.exceptions import Forbidden


def verify(odoo):
    if odoo.cr.dbname != "erp_analyst19":
        raise RuntimeError("Not the synthetic stand")
    scope = json.loads(Path("/var/lib/odoo/scope.json").read_text())
    actors = {label: odoo.ref(f"erp_analyst_reader.{label}_user").id for label in ("snapshot", "analyst")}
    for label, uid in actors.items():
        with odoo.registry.cursor() as cr:
            cr.execute("SET TRANSACTION READ ONLY")
            context = api.Environment(cr, uid, {"lang": "en_US", "tz": "UTC"})
            if context.su or context.is_admin() or context.is_system():
                raise RuntimeError("Unexpected administrative access")
            records = {model: context[model].browse(ids) for model, ids in scope.items()}
            orders = records["sale.order"]
            quants = records["stock.quant"]
            warehouses = records["stock.warehouse"]
            products = records["product.product"]
            lines = records["sale.order.line"] = orders.order_line
            moves = records["stock.move"] = records["stock.picking"].move_ids
            records["stock.location"] = (
                warehouses.lot_stock_id | quants.location_id | moves.location_id | moves.location_dest_id
            )
            records["uom.uom"] = (
                context.ref("uom.product_uom_meter")
                | context.ref("uom.product_uom_unit")
                | products.uom_id
                | moves.product_uom
                | lines.product_uom_id
            )
            records["res.currency"] = orders.currency_id
            for model, rows in records.items():
                rows.check_access("read")
                if context[model].has_access("create") or any(
                    row.has_access(op) for row in rows for op in ("write", "unlink")
                ):
                    raise RuntimeError(f"Unwanted mutation right for {model}")
                print(label, model, len(rows), "read only")
            for model in ("purchase.order", "account.move"):
                if context[model].has_access("read"):
                    raise RuntimeError(f"Unwanted read right for {model}")
            print(
                label,
                "no admin, no purchase/invoice access;",
                {k: len(v) for k, v in snapshot(context).items()},
            )

    with odoo.registry.cursor() as cr:
        cr.execute("SET TRANSACTION READ ONLY")
        service = api.Environment(cr, actors["snapshot"], {"lang": "en_US", "tz": "UTC"})
        for model in ("sale.order.line", "stock.move", "stock.location", "uom.uom", "res.currency"):
            for uid in actors.values():
                require_denial(service, model, uid)
        for flag in ("is_admin", "is_system"):
            for uid in actors.values():
                require_no_admin(service, flag, uid)
        print("Fail-closed (shell-only simulated denials): 10 record-access + 4 administrator-role checks.")


def require_denial(service, model, uid):
    """Simulate a denial on a derived model in this isolated shell only, without DB writes."""
    cls = type(service[model])
    check_access = cls.check_access
    denied = False

    def deny_read(records, operation):
        nonlocal denied
        if records and records.env.uid == uid and operation == "read":
            denied = True
            raise AccessError("Isolated verify: simulated scope denial")
        return check_access(records, operation)

    with patch.object(cls, "check_access", deny_read):
        try:
            snapshot(service)
        except AccessError:
            if denied:
                return
    raise RuntimeError(f"Derived model did not fail closed: {model}")


def require_no_admin(service, flag, uid):
    """Exercise both Odoo privilege tests for both readers, process-local only."""
    cls = type(service)
    original = getattr(cls, flag)

    def simulate_role(environment):
        return environment.uid == uid or original(environment)

    with patch.object(cls, flag, simulate_role):
        try:
            snapshot(service)
        except Forbidden:
            return
    raise RuntimeError("An administrative reader could obtain a snapshot")


verify(env)  # noqa: F821  (Odoo shell supplies env)
