"""Synthetic business events; executed only inside the isolated Odoo shell."""

import json
import secrets
from datetime import datetime
from pathlib import Path

from odoo import Command, api
from odoo.tools.translate import load_language

# Source events, not reporting rows. Use actual confirmation, reservation,
# delivery/return and invoice workflows. Shipping dates are UTC calendar days.
CLIENTS = [
    ("Аврора", "Казань"),
    ("Спектр", "Омск"),
    ("Орбита", "Пермь"),
    ("Контур", "Томск"),
    ("Маяк", "Москва"),
]
PRODUCTS = {
    # mnemonic: code, label, sale price, cost, category
    "C": ("CAB-01", "Кабель", 120, 80, "Проводники"),
    "P": ("PLG-02", "Штекер", 60, 35, "Электрофурнитура"),
    "L": ("LMP-03", "Светильник", 1500, 900, "Освещение"),
    "S": ("SKT-04", "Розетка", 350, 220, "Электрофурнитура"),
}
# Number, order date, shipment date (x=cancel, empty=awaiting shipment),
# customer index (1-based), warehouse (0=main/1=north), ordered lines in base UoM.
ORDERS = [
    (1001, "02-05", "02-07", 2, 0, {"C": 60, "P": 14}),
    (1002, "02-10", "02-11", 1, 1, {"L": 4, "S": 7}),
    (1003, "02-17", "x", 4, 0, {"P": 30}),
    (1004, "02-26", "03-01", 3, 0, {"S": 12}),
    (1005, "03-02", "03-04", 1, 0, {"C": 100, "P": 10}),
    (1006, "03-03", "03-05", 2, 0, {"S": 12}),
    (1007, "03-04", "x", 3, 0, {"L": 20}),
    (1008, "03-08", "03-10", 1, 1, {"L": 5, "C": 20}),
    (1009, "03-10", "03-11", 4, 0, {"P": 30, "S": 6}),
    (1010, "04-01", "04-04", 1, 0, {"C": 110, "P": 20}),
    (1011, "04-09", "04-12", 2, 1, {"S": 20}),
    (1012, "04-28", "05-02", 1, 1, {"C": 60, "L": 8}),
    (1013, "05-10", "05-12", 4, 0, {"P": 20, "S": 7}),
    (1014, "05-17", "05-20", 1, 0, {"L": 9}),
    (1015, "05-21", "x", 2, 1, {"C": 10}),
    (1016, "06-01", "06-02", 3, 1, {"S": 9, "C": 40}),
    (1017, "06-13", "06-16", 1, 0, {"C": 80, "S": 16}),
    (1018, "06-28", "07-02", 2, 0, {"L": 14}),
    (1019, "07-06", "07-07", 1, 1, {"C": 75, "L": 11}),
    (1020, "07-11", "07-13", 4, 0, {"P": 45, "S": 25}),
    (1021, "07-26", "07-28", 1, 0, {"P": 100, "C": 125}),
    (1022, "08-02", "08-06", 3, 0, {"L": 5, "P": 35}),
    (1023, "08-11", "08-15", 1, 1, {"S": 18, "C": 50}),
    (1024, "08-18", "x", 1, 0, {"L": 5, "C": 100}),
    (1025, "09-01", "09-03", 2, 1, {"P": 20, "C": 55}),
    (1026, "09-07", "09-11", 1, 0, {"L": 19, "C": 150}),
    (1027, "09-14", "09-16", 4, 0, {"P": 80, "L": 7}),
    (1028, "09-25", "", 1, 0, {"C": 30, "P": 6}),
    (1029, "09-26", "", 3, 1, {"S": 4}),
    (1030, "09-28", "", 2, 0, {"L": 3}),
    (1031, "09-30", "", 1, 1, {"C": 45}),
]


def instant(month_day):
    return datetime.fromisoformat(f"2026-{month_day} 10:00:00")


def finish(picking, day):
    """Post via standard workflow first; Odoo stamps today, so backdate history."""
    picking.ensure_one()
    when = instant(day)
    picking.scheduled_date = when
    picking.action_assign()
    for move in picking.move_ids:
        move.quantity = move.product_uom_qty
        move.picked = True
    picking.with_context(skip_backorder=True, skip_immediate=True).button_validate()
    if picking.state != "done":
        raise RuntimeError(f"Picking {picking.name} not done")
    picking.date_done = when
    picking.move_line_ids.write({"date": when})


def post(invoice, day):
    invoice.ensure_one()
    invoice.write({"invoice_date": instant(day).date(), "date": instant(day).date()})
    invoice.action_post()
    if invoice.state != "posted" or invoice.currency_id.name != "RUB":
        raise RuntimeError(f"Unexpected invoice state: {invoice.state}, {invoice.currency_id.name}")


def prepare(odoo):
    if odoo.cr.dbname != "erp_analyst19" or not odoo.su:
        raise RuntimeError("Dedicated demo bootstrap only")
    if odoo["sale.order"].search_count([]) or odoo["purchase.order"].search_count([]):
        raise RuntimeError("Refusing to overwrite an existing data set")

    load_language(odoo.cr, "ru_RU")
    company = odoo.company
    currency = odoo.ref("base.RUB")
    currency.active = True
    company.write(
        {
            "name": "Световой контур · Учебная компания",
            "currency_id": currency.id,
            "country_id": odoo.ref("base.ru").id,
        }
    )
    if not company.chart_template:
        odoo["account.chart.template"].try_loading("generic_coa", company, install_demo=False)
    if company.currency_id != currency:
        raise RuntimeError("RUB accounting required")
    odoo["ir.config_parameter"].set_param("web.base.url", "http://127.0.0.1:18069")
    odoo["ir.config_parameter"].set_param("web.base.url.freeze", True)
    odoo.ref("base.user_admin").write({"password": secrets.token_hex(48)})
    # Odoo keeps a separate user template. Do not copy its default privileges.
    group = odoo.ref("erp_analyst_reader.group_reader")
    for login, name in (("snapshot", "Сервис чтения ERP"), ("analyst", "Аналитик демо")):
        user = (
            odoo["res.users"]
            .with_context(no_reset_password=True)
            .create(
                {
                    "name": name,
                    "login": login,
                    "company_id": company.id,
                    "company_ids": [Command.set([company.id])],
                    "group_ids": [Command.set([group.id])],
                    "tz": "Europe/Moscow",
                    "lang": "ru_RU" if login == "analyst" else "en_US",
                    **({"password": Path("/tmp/viewer.key").read_text()} if login == "analyst" else {}),
                }
            )
        )
        odoo["ir.model.data"].create(
            {
                "module": "erp_analyst_reader",
                "name": login + "_user",
                "model": "res.users",
                "res_id": user.id,
                "noupdate": True,
            }
        )

    customers = odoo["res.partner"].create(
        [
            {"name": name, "is_company": True, "ref": f"CU-{ix:02d}", "city": city, "customer_rank": 1}
            for ix, (name, city) in enumerate(CLIENTS, 1)
        ]
    )
    vendor = odoo["res.partner"].create(
        {
            "name": "Медная линия · Учебный поставщик",
            "is_company": True,
            "supplier_rank": 1,
        }
    )
    categories = {
        label: odoo["product.category"].create({"name": label})
        for label in sorted({p[4] for p in PRODUCTS.values()})
    }
    prices = odoo["product.pricelist"].create({"name": "Учебный · RUB", "currency_id": currency.id})
    products = {}
    for key, (sku, name, price, cost, category) in PRODUCTS.items():
        uom = "uom.product_uom_meter" if key == "C" else "uom.product_uom_unit"
        products[key] = odoo["product.product"].create(
            {
                "name": name,
                "default_code": sku,
                "is_storable": True,
                "type": "consu",
                "uom_id": odoo.ref(uom).id,
                "list_price": price,
                "standard_price": cost,
                "invoice_policy": "order",
                "categ_id": categories[category].id,
                "taxes_id": [Command.clear()],
                "supplier_taxes_id": [Command.clear()],
            }
        )

    main = odoo["stock.warehouse"].search([("company_id", "=", company.id)])
    main.ensure_one()
    main.write({"name": "Основной", "code": "MAIN"})
    north = odoo["stock.warehouse"].create(
        {
            "name": "Северный",
            "code": "NORTH",
            "company_id": company.id,
        }
    )
    warehouses = [main, north]

    def line(key, qty, *, purchase=False):
        product = products[key]
        return Command.create(
            {
                "name": product.name,
                "product_id": product.id,
                "product_uom_id": product.uom_id.id,
                "product_qty" if purchase else "product_uom_qty": qty,
                "price_unit": PRODUCTS[key][3 if purchase else 2],
                "tax_ids": [Command.clear()],
            }
        )

    def purchase(day, arrived, warehouse, units):
        po = odoo["purchase.order"].create(
            {
                "partner_id": vendor.id,
                "date_order": instant(day),
                "currency_id": currency.id,
                "picking_type_id": warehouse.in_type_id.id,
                "order_line": [line(k, qty, purchase=True) for k, qty in units.items()],
            }
        )
        po.button_confirm()
        po.date_approve = instant(day)
        finish(po.picking_ids, arrived)
        po.action_create_invoice()
        post(po.invoice_ids, arrived)
        if po.invoice_ids.amount_total != po.amount_total:
            raise RuntimeError("Purchase bill differs from purchase order")

    def transfer(day, src, dst, units):
        loc = {"location_id": src.lot_stock_id.id, "location_dest_id": dst.lot_stock_id.id}
        picking = odoo["stock.picking"].create(
            {
                "picking_type_id": src.int_type_id.id,
                "scheduled_date": instant(day),
                **loc,
                "origin": f"{src.code} → {dst.code}",
                "move_ids": [
                    Command.create(
                        {
                            "product_id": products[k].id,
                            "product_uom": products[k].uom_id.id,
                            "product_uom_qty": qty,
                            **loc,
                        }
                    )
                    for k, qty in units.items()
                ],
            }
        )
        picking.action_confirm()
        finish(picking, day)

    purchase("02-01", "02-02", main, {"C": 1200, "P": 300, "L": 90, "S": 200})
    purchase("02-01", "02-03", north, {"C": 450, "P": 90, "L": 50, "S": 90})
    transfer("02-04", main, north, {"C": 100, "P": 20})
    # Physical returns are not financial credits or negative shipments.
    returns = {1010: ("04-08", "C", 10), 1023: ("08-23", "S", 3)}
    for number, day, shipped, customer, site, units in ORDERS:
        if number == 1013:
            purchase("05-04", "05-08", main, {"C": 300, "P": 150, "L": 40, "S": 65})
        if number == 1022:
            transfer("08-01", north, main, {"L": 6})
        so = odoo["sale.order"].create(
            {
                "name": f"SO-{number}",
                "partner_id": customers[customer - 1].id,
                "date_order": instant(day),
                "warehouse_id": warehouses[site].id,
                "pricelist_id": prices.id,
                "order_line": [line(k, qty) for k, qty in units.items()],
            }
        )
        so.action_confirm()
        so.date_order = instant(day)
        if shipped == "x":
            so.action_cancel()
            continue
        if not shipped:
            so.picking_ids.scheduled_date = instant(day)
            so.picking_ids.action_assign()
            if so.picking_ids.state != "assigned":
                raise RuntimeError("Order is not fully reserved")
            continue
        transfer_out = so.picking_ids
        finish(transfer_out, shipped)
        invoice = so._create_invoices()
        post(invoice, shipped)
        if invoice.amount_total != so.amount_total:
            raise RuntimeError("Invoice differs from sales order")
        if number in returns:
            returned, key, qty = returns[number]
            wizard = (
                odoo["stock.return.picking"]
                .with_context(
                    active_id=transfer_out.id, active_ids=transfer_out.ids, active_model="stock.picking"
                )
                .create({})
            )
            wizard.product_return_moves.filtered(lambda r: r.product_id == products[key]).quantity = qty
            result = wizard.action_create_returns()
            finish(odoo["stock.picking"].browse(result["res_id"]), returned)

    # Freeze only the *authorized identities*. Quantities, dates, links and
    # status are re-read by the restricted ORM account in every transaction.
    scope = {
        "res.partner": customers.ids,
        "stock.warehouse": [w.id for w in warehouses],
        "product.product": [p.id for p in products.values()],
        "sale.order": odoo["sale.order"].search([], order="name").ids,
        "stock.quant": odoo["stock.quant"]
        .search(
            [
                ("location_id", "in", [w.lot_stock_id.id for w in warehouses]),
            ],
            order="id",
        )
        .ids,
        "stock.picking": odoo["stock.picking"].search([], order="id").ids,
    }
    if len(scope["stock.quant"]) != 8 or len(scope["sale.order"]) != len(ORDERS):
        raise RuntimeError("Unexpected scenario scope")
    odoo.cr.commit()
    Path("/var/lib/odoo/scope.json").write_text(json.dumps(scope))
    Path("/tmp/seed_complete").touch()
    print("Demo events posted and scope established.")


prepare(
    api.Environment(
        env.cr,  # noqa: F821  (Odoo shell supplies env)
        env.uid,  # noqa: F821
        {
            "lang": "en_US",
            "tz": "UTC",
            "tracking_disable": True,
            "mail_create_nosubscribe": True,
        },
        su=True,
    )
)
