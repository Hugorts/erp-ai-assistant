# Reporting data model · v3

The assistant can read **one of two separate fictional companies** per process.
The names and codes overlap intentionally. Never join, cache or reconcile the two datasets
against one another. A card for `SO-1001` in Odoo is not a source for the same number in Quick.

| Profile | System of record | Access | Snapshot |
|---|---|---|---|
| Quick, or Portable with `ERP_SOURCE=postgres` | PostgreSQL 18, [seed](../database/demo.sql), 1–14 March 2026 | Dedicated `erp_reader`. Five explicit `SELECT` statements on `erp_api` views, not `erp_core`. | One read-only [REPEATABLE READ transaction](https://www.postgresql.org/docs/18/transaction-iso.html) per analytical turn. |
| Full Local, `ERP_SOURCE=odoo` | Odoo 19, [scenario](../odoo_demo/bootstrap/seed.py), February–September 2026 | An [Odoo module](../odoo_demo/addons/erp_analyst_reader/reader.py) serves a fixed signed request on loopback. A non-superuser ORM environment checks read access to scoped IDs. | A single read-only transaction in Odoo. No direct backend access to its PostgreSQL database. |

[Snapshot adapter](../database/snapshot.py) → [metric definitions, allowed combinations and examples](metrics.md) → [v3 API response](../app/contracts.py).
There is no scheduled sync or write-back. Every comparison re-reads both periods in one turn.
Follow-ups reuse selectors, not previously computed numbers.

## Quick: private tables and derived events

```mermaid
erDiagram
    customer ||--o{ sales_order : places
    sales_order ||--|{ order_line : contains
    product ||--o{ order_line : identifies
    warehouse ||--o{ order_line : fulfills
    product ||--o{ warehouse_doc : identifies
    warehouse o|--o{ warehouse_doc : dispatches
    warehouse ||--o{ warehouse_doc : receives

    customer {
        varchar customer_code PK
        varchar customer UK
        varchar city
    }
    sales_order {
        varchar order_no PK
        varchar customer_code FK
        date ordered_on
        varchar state
        date sold_on "only on completion"
    }
    order_line {
        varchar order_no PK,FK
        varchar sku PK,FK
        varchar site FK
        int qty
        numeric unit_price "RUB per unit"
    }
    product {
        varchar sku PK
        varchar product UK
        varchar unit "metres or pieces"
    }
    warehouse {
        varchar site PK
        varchar warehouse UK
    }
    warehouse_doc {
        varchar document PK
        date moved_on
        varchar sku FK
        int qty
        varchar from_site FK "null for receipt"
        varchar to_site FK
    }
```

Each seeded order has at least one line, with one line per SKU and one fulfillment site per line.
The line key enforces uniqueness; the nonempty-order rule is a seed invariant, not a database trigger.
The dataset contains 5 customers, 8 orders, 11 lines, 4 products, 2 warehouses and 5 warehouse documents.

`order_totals` groups by order before any stock calculation. `events` combines receipts and transfers with
shipments generated from completed lines. A transfer is one event, with a negative ledger entry at origin
and a positive one at destination. A confirmed line reserves quantity once. Pairs without activity or
reservation are absent, not a fabricated zero balance. The public views do not expose order lines.
Bootstrap roles are cluster-wide. Only run the script on a fresh isolated demo instance.

## Full: scoped ORM relationships

This is a logical ERD of the reader, **not** a replica of the Odoo schema. Dashed relationships describe
lookups such as a return's link to its original shipment. Scope is fixed at bootstrap, not discovered by
query. A standard Odoo deployment can have many more locations and quants per SKU.

```mermaid
erDiagram
    RES_PARTNER ||--o{ SALE_ORDER : places
    SALE_ORDER ||--|{ SALE_ORDER_LINE : contains
    PRODUCT_PRODUCT ||--o{ SALE_ORDER_LINE : prices
    STOCK_PICKING ||--|{ STOCK_MOVE : contains
    PRODUCT_PRODUCT ||--o{ STOCK_MOVE : moves
    SALE_ORDER_LINE o|..o{ STOCK_MOVE : ships
    STOCK_MOVE o|..o{ STOCK_MOVE : reverses
    STOCK_LOCATION ||--o{ STOCK_MOVE : origin
    STOCK_LOCATION ||--o{ STOCK_MOVE : destination
    STOCK_WAREHOUSE o|..|| STOCK_LOCATION : lot_stock_id
    STOCK_LOCATION ||--o{ STOCK_QUANT : holds
    PRODUCT_PRODUCT ||--o{ STOCK_QUANT : counted
    SALE_ORDER {
        int id PK
        string name
        int partner_id FK
        datetime date_order
        string state
        decimal amount_total
    }
    SALE_ORDER_LINE {
        int order_id FK
        int product_id FK
        decimal product_uom_qty
        decimal price_total
    }
    STOCK_MOVE {
        int picking_id FK
        int product_id FK
        int sale_line_id FK
        int origin_returned_move_id FK
        decimal quantity
    }
    STOCK_QUANT {
        int id PK
        int product_id FK
        int location_id FK
        decimal quantity
        decimal reserved_quantity
    }
```

The seed confirms orders, reserves stock, validates deliveries, performs returns and posts invoices.
Purchases, invoices and supplier bills are not report projections. Shipment dates are UTC calendar dates
in this dataset; a rollout using another business timezone needs an explicit conversion rule.

## Data dictionary and field mapping

All five arrays are required. Text is Unicode; identifiers are strings, never arithmetic inputs.
Dates are calendar dates serialized as `YYYY-MM-DD`, amounts are in RUB, counts are integral and
quantities use the item's base unit. The adapter converts numeric inputs to decimal before aggregation.
Unless marked nullable or Full-only, a field belongs to both profiles.

| Projection and grain | Identity / relationship | Fields, types and source mapping |
|---|---|---|
| `customers` · one row per customer | `customer_code` (text, unique), `customer` (text) | Quick `customer.customer_code/customer/city`; Full `res.partner.ref/name/city`. `city` text. `order_count` integer across **all** order statuses. `sales_amount` money summed over completed orders. A customer exists even with zero orders. |
| `orders` · one row per order | `order_no` (text, unique), `customer_code` and `customer` from customer | `ordered_on` date from `sales_order.ordered_on` / `sale.order.date_order`; `order_no` from `sales_order.order_no` / `sale.order.name`. `state` enum below. `amount` money, including the original amount on a cancelled document: Quick `Σ(qty × unit_price)`, Full `sale.order.amount_total`. |
| `sales` · zero or one row per order | `order_no` → completed `orders` row; same customer, amount and optional lines | `sold_on` date from `sales_order.sold_on` / latest `stock.picking.date_done` among outbound deliveries completing the order. The order can enter `orders` in a different month. |
| `stock` · one row per (SKU, warehouse) in these seeds | `sku`, `product`, `warehouse` and `unit` (all text) | Quick `product` and `warehouse` joined to the ledger. Full `product.product.default_code/name/uom_id` and `stock.warehouse.name` via `lot_stock_id`. `on_hand` and `reserved` quantities: signed ledger and confirmed demand / `stock.quant.quantity` and `reserved_quantity`. |
| `moves` · one row per posted item movement, not per document | `document` text is **not unique**; `sku`, `product`, `unit` as above. Full `order_no` text nullable | `moved_on` date, `kind` enum, `qty` positive quantity, `origin` and `destination` nullable warehouse names. Quick `events`, `document` is the order number for a shipment. Full `stock.picking.name/date_done` + `stock.move.quantity/location_id/location_dest_id`. Outbound `sale_line_id.order_id.name` identifies the order; returns go via `origin_returned_move_id`. |
| `orders[].lines[]` and `sales[].lines[]` · Full only | (parent `order_no`, `sku`), no duplicate SKU within the seeded order | Non-display `sale.order.line` only. `sku`, `product`, `unit` as above; `qty` = `product_uom_qty`; `amount` = `price_total`. Line amounts must add up to `amount_total`. No price inference from a shipment or stock row. |

### Status and direction mapping

| Value | Quick | Full Local |
|---|---|---|
| `cancelled` | Explicit state; no movement or reservation | `sale.order.state = cancel`, no outbound deliveries allowed |
| `confirmed` | Explicit state; reserved, not shipped | `state = sale` and delivered quantities do not yet match demand for all products |
| `completed` | Explicit state with `sold_on` | `state = sale` and cumulative outbound quantities exactly equal all ordered quantities. Not an invoice state. |
| `receipt` | No source site | Supplier → internal; `origin = null` |
| `shipment` | Derived from completed lines | Internal → customer; `destination = null` |
| `transfer` | Two different sites | Internal → internal, different mapped sites |
| `return` | Not seeded | Customer → internal; `origin = null`; adjusts inventory but does not reduce gross sales |

The Full demo supports one base unit per product (`м` or `шт`), one company, one currency, a single
internal stock location per warehouse and one scoped quant per SKU/location. No package, owner, lot,
multi-currency or serial-number analysis. These restrictions are demo assumptions, not Odoo defaults.
The adapter rejects unsupported movements rather than inferring a location or unit.

### Provenance and access

Full includes `record: {model, id, name, url}` on each parent row, not each nested line.
The [reader client](../database/odoo_reader.py) constructs a local form URL from a validated positive
integer ID and a fixed action. It never trusts a URL from a document, question, database or model.
The app independently validates that target in [Record](../app/contracts.py).

| Array | Odoo model | Action segment |
|---|---|---|
| customers | `res.partner` | `erp-demo-customers` |
| orders, sales | `sale.order` | `erp-demo-orders` |
| stock | `stock.quant` | `erp-demo-stock` |
| moves | `stock.picking` | `erp-demo-moves` |

IDs belong to a particular installation and may change on reset. An Odoo browser session must have
permission to open the form. Quick never invents links. The demo has a shared reader, not per-user
authorization or a multi-tenant deployment.

The ORM scopes each parent set to at most 500 IDs and bounds order lines and moves at 2,000 each.
The client rejects responses over 1,000,000 bytes; local transport timeout: 4 s. Quick inherits
3 s connect / 2 s statement / 500 ms lock / 5 s idle transaction limits. The v3 reader validates
five arrays, unique orders and sold orders, matching completion/date/amount/customer/line facts,
customer aggregates and unique SKU/site rows. A failed check is a source failure, never an empty report.
The legacy `query()` in [postgres_client.py](../database/postgres_client.py) serves the
separate compatibility endpoint with a 25-row display cap. v3 never computes totals from it.

## Control totals for fresh seeds

| Check | Quick | Full |
|---|---:|---:|
| Customers / SKUs / sites | 5 / 4 / 2 | 5 / 4 / 2 |
| Orders / order lines in source | 8 / 11 | 31 / 51 |
| Completed / confirmed / cancelled | 4 / 3 / 1 | 23 / 4 / 4 |
| Order total excluding cancellations | 40,100 ₽ | 317,900 ₽ |
| Gross sales | 30,600 ₽ | 302,640 ₽ |
| Confirmed, not fully shipped | 9,500 ₽ | 15,260 ₽ |
| Cancelled, shown separately | 30,000 ₽ | 52,500 ₽ |
| Stock rows / movement rows / distinct movement documents | 5 / 12 / 9 | 8 / 58 / 30 |
| Cable on hand / reserved / free, main warehouse (m) | 120 / 30 / 90 | 785 / 30 / 755 |
| Cable on hand / reserved / free, north warehouse (m) | 60 / 0 / 60 | 250 / 45 / 205 |

**Boundary check.** In Full, `SO-1018` was ordered on 28 June and fully shipped on 2 July.
July orders are 57,950 ₽, sales are 78,950 ₽; the −21,000 ₽ difference is exactly this document.
In Quick, Аврора has 26,100 ₽ in orders and 22,500 ₽ in sales. `SO-1006` accounts for the 3,600 ₽ gap.
See [live Quick checks](../tests/test_metrics_benchmark.py), [live Full checks](../tests/test_metrics_odoo.py)
and [metric test instructions](metrics.md#verification).
