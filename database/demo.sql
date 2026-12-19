-- One-time bootstrap. Run only as postgres in a NEW erp_demo on an isolated
-- cluster. The demo uses a private Unix socket, not a reader password.
BEGIN;

DO $$
BEGIN
    IF current_database() <> 'erp_demo' OR current_user <> 'postgres' THEN
        RAISE EXCEPTION 'A dedicated erp_demo and its bootstrap administrator are required';
    END IF;
END
$$;

CREATE ROLE erp_demo_owner NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE;
CREATE ROLE erp_reader LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
    NOINHERIT NOREPLICATION NOBYPASSRLS CONNECTION LIMIT 8;

REVOKE ALL ON DATABASE erp_demo FROM PUBLIC;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT CONNECT ON DATABASE erp_demo TO erp_reader;
ALTER ROLE erp_reader IN DATABASE erp_demo SET search_path = pg_catalog;
ALTER ROLE erp_reader IN DATABASE erp_demo SET default_transaction_read_only = on;
ALTER ROLE erp_reader IN DATABASE erp_demo SET statement_timeout = '2s';
ALTER ROLE erp_reader IN DATABASE erp_demo SET lock_timeout = '500ms';
ALTER ROLE erp_reader IN DATABASE erp_demo SET idle_in_transaction_session_timeout = '5s';
ALTER ROLE erp_reader IN DATABASE erp_demo SET temp_file_limit = '4MB';

CREATE SCHEMA erp_core AUTHORIZATION erp_demo_owner;
CREATE SCHEMA erp_api AUTHORIZATION erp_demo_owner;
SET LOCAL ROLE erp_demo_owner;
SET LOCAL search_path = pg_catalog;
REVOKE ALL ON SCHEMA erp_core, erp_api FROM PUBLIC;

CREATE TABLE erp_core.customer (
    customer_code varchar(16) PRIMARY KEY,
    customer varchar(80) NOT NULL UNIQUE,
    city varchar(80) NOT NULL
);
CREATE TABLE erp_core.product (
    sku varchar(16) PRIMARY KEY,
    product varchar(80) NOT NULL UNIQUE,
    unit varchar(4) NOT NULL CHECK (unit IN ('шт', 'м'))
);
CREATE TABLE erp_core.warehouse (
    site varchar(16) PRIMARY KEY,
    warehouse varchar(80) NOT NULL UNIQUE
);
CREATE TABLE erp_core.sales_order (
    order_no varchar(16) PRIMARY KEY,
    customer_code varchar(16) NOT NULL REFERENCES erp_core.customer,
    ordered_on date NOT NULL,
    state varchar(12) NOT NULL CHECK (state IN ('confirmed', 'completed', 'cancelled')),
    sold_on date,
    CHECK ((state = 'completed') = (sold_on IS NOT NULL)),
    CHECK (sold_on >= ordered_on)
);
CREATE TABLE erp_core.order_line (
    order_no varchar(16) REFERENCES erp_core.sales_order,
    sku varchar(16) REFERENCES erp_core.product,
    site varchar(16) NOT NULL REFERENCES erp_core.warehouse,
    qty integer NOT NULL CHECK (qty > 0),
    unit_price numeric(10,2) NOT NULL CHECK (unit_price >= 0),
    PRIMARY KEY (order_no, sku)
);
-- One line per receipt or transfer. Shipment rows are derived, never re-entered.
CREATE TABLE erp_core.warehouse_doc (
    document varchar(16) PRIMARY KEY,
    moved_on date NOT NULL,
    sku varchar(16) NOT NULL REFERENCES erp_core.product,
    qty integer NOT NULL CHECK (qty > 0),
    from_site varchar(16) REFERENCES erp_core.warehouse,
    to_site varchar(16) NOT NULL REFERENCES erp_core.warehouse,
    CHECK (from_site IS DISTINCT FROM to_site)
);

-- Fictional companies and transactions, no personal contacts.
INSERT INTO erp_core.customer VALUES
    ('CU-01', 'Аврора', 'Казань'),
    ('CU-02', 'Спектр', 'Омск'),
    ('CU-03', 'Орбита', 'Пермь'),
    ('CU-04', 'Контур', 'Томск'),
    ('CU-05', 'Маяк', 'Москва');
INSERT INTO erp_core.product VALUES
    ('CAB-01', 'Кабель', 'м'),
    ('PLG-02', 'Штекер', 'шт'),
    ('LMP-03', 'Светильник', 'шт'),
    ('SKT-04', 'Розетка', 'шт');
INSERT INTO erp_core.warehouse VALUES
    ('MAIN', 'Основной'),
    ('NORTH', 'Северный');
INSERT INTO erp_core.sales_order VALUES
    ('SO-1001', 'CU-01', '2026-03-02', 'completed', '2026-03-04'),
    ('SO-1002', 'CU-02', '2026-03-03', 'completed', '2026-03-05'),
    ('SO-1003', 'CU-03', '2026-03-04', 'cancelled', NULL),
    ('SO-1004', 'CU-01', '2026-03-08', 'completed', '2026-03-10'),
    ('SO-1005', 'CU-04', '2026-03-10', 'completed', '2026-03-11'),
    ('SO-1006', 'CU-01', '2026-03-12', 'confirmed', NULL),
    ('SO-1007', 'CU-03', '2026-03-13', 'confirmed', NULL),
    ('SO-1008', 'CU-02', '2026-03-14', 'confirmed', NULL);
INSERT INTO erp_core.order_line VALUES
    ('SO-1001', 'CAB-01', 'MAIN', 100, 120.00),
    ('SO-1001', 'PLG-02', 'MAIN', 10, 60.00),
    ('SO-1002', 'SKT-04', 'MAIN', 12, 350.00),
    ('SO-1003', 'LMP-03', 'MAIN', 20, 1500.00),
    ('SO-1004', 'LMP-03', 'MAIN', 5, 1500.00),
    ('SO-1004', 'CAB-01', 'NORTH', 20, 120.00),
    ('SO-1005', 'PLG-02', 'MAIN', 30, 60.00),
    ('SO-1005', 'SKT-04', 'MAIN', 6, 350.00),
    ('SO-1006', 'CAB-01', 'MAIN', 30, 120.00),
    ('SO-1007', 'SKT-04', 'MAIN', 4, 350.00),
    ('SO-1008', 'LMP-03', 'MAIN', 3, 1500.00);
INSERT INTO erp_core.warehouse_doc VALUES
    ('IN-001', '2026-03-01', 'CAB-01', 300, NULL, 'MAIN'),
    ('IN-002', '2026-03-01', 'PLG-02', 80, NULL, 'MAIN'),
    ('IN-003', '2026-03-01', 'LMP-03', 20, NULL, 'MAIN'),
    ('IN-004', '2026-03-01', 'SKT-04', 25, NULL, 'MAIN'),
    ('TR-001', '2026-03-06', 'CAB-01', 80, 'MAIN', 'NORTH');

-- Aggregate money exactly once, before any join to inventory.
CREATE VIEW erp_core.order_totals AS
SELECT o.order_no, o.customer_code, c.customer, o.ordered_on, o.state, o.sold_on,
       sum(l.qty * l.unit_price) AS amount
FROM erp_core.sales_order o
JOIN erp_core.customer c USING (customer_code)
JOIN erp_core.order_line l USING (order_no)
GROUP BY o.order_no, c.customer;

CREATE VIEW erp_core.events AS
SELECT document, moved_on, sku, qty, from_site, to_site,
       CASE WHEN from_site IS NULL THEN 'receipt' ELSE 'transfer' END AS kind
FROM erp_core.warehouse_doc
UNION ALL
SELECT o.order_no, o.sold_on, l.sku, l.qty, l.site, NULL, 'shipment'
FROM erp_core.sales_order o
JOIN erp_core.order_line l USING (order_no)
WHERE o.state = 'completed';

CREATE VIEW erp_api.customers WITH (security_barrier = true) AS
SELECT c.customer_code, c.customer, c.city, count(o.order_no) AS order_count,
       coalesce(sum(o.amount) FILTER (WHERE o.state = 'completed'), 0) AS sales_amount
FROM erp_core.customer c
LEFT JOIN erp_core.order_totals o USING (customer_code)
GROUP BY c.customer_code;

CREATE VIEW erp_api.orders WITH (security_barrier = true) AS
SELECT order_no, ordered_on, customer_code, customer, state, amount
FROM erp_core.order_totals;

CREATE VIEW erp_api.sales WITH (security_barrier = true) AS
SELECT sold_on, order_no, customer_code, customer, amount
FROM erp_core.order_totals
WHERE state = 'completed';

CREATE VIEW erp_api.stock WITH (security_barrier = true) AS
WITH ledger AS (
    SELECT sku, to_site AS site, qty AS delta, 0 AS held
    FROM erp_core.events WHERE to_site IS NOT NULL
    UNION ALL
    SELECT sku, from_site, -qty, 0
    FROM erp_core.events WHERE from_site IS NOT NULL
    UNION ALL
    SELECT l.sku, l.site, 0, l.qty
    FROM erp_core.order_line l
    JOIN erp_core.sales_order o USING (order_no)
    WHERE o.state = 'confirmed'
)
SELECT sku, p.product, w.warehouse, p.unit, sum(delta) AS on_hand, sum(held) AS reserved
FROM ledger
JOIN erp_core.product p USING (sku)
JOIN erp_core.warehouse w USING (site)
GROUP BY sku, p.product, w.warehouse, p.unit;

CREATE VIEW erp_api.moves WITH (security_barrier = true) AS
SELECT e.moved_on, e.kind, e.sku, p.product, e.qty, p.unit,
       src.warehouse AS origin, dst.warehouse AS destination, e.document
FROM erp_core.events e
JOIN erp_core.product p USING (sku)
LEFT JOIN erp_core.warehouse src ON src.site = e.from_site
LEFT JOIN erp_core.warehouse dst ON dst.site = e.to_site;

GRANT USAGE ON SCHEMA erp_api TO erp_reader;
GRANT SELECT ON erp_api.customers, erp_api.orders, erp_api.sales,
    erp_api.stock, erp_api.moves TO erp_reader;
COMMIT;
