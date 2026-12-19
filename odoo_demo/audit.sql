-- Isolated acceptance only. Never called by the running assistant.
BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY;
SELECT current_setting('server_version') AS pg, current_setting('listen_addresses') AS listen;
SELECT rolname, rolsuper, rolcreatedb, rolcreaterole, rolreplication FROM pg_roles WHERE rolname='odoo';
SELECT login, active, password IS NULL AS password_absent FROM res_users WHERE login IN ('snapshot','analyst');
SELECT state,count(*) AS orders,sum(amount_total) AS ordered FROM sale_order GROUP BY state ORDER BY 1;
SELECT so.state, count(*) AS lines,sum(sol.price_total) AS ordered FROM sale_order so
  JOIN sale_order_line sol ON sol.order_id=so.id GROUP BY so.state ORDER BY 1;
SELECT state, count(*) AS purchases, sum(amount_total) AS amount FROM purchase_order GROUP BY state;
SELECT so.delivery_status, count(*) AS sale_orders, sum(so.amount_total) AS amount
  FROM sale_order so WHERE so.state='sale' GROUP BY so.delivery_status ORDER BY 1;
SELECT state, move_type,count(*) AS invoices,sum(amount_total) AS amount FROM account_move
  WHERE move_type IN ('out_invoice','in_invoice') GROUP BY state,move_type ORDER BY 1,2;
SELECT date_part('quarter',i.invoice_date) AS quarter, count(*) AS invoices, sum(i.amount_total) AS sales,
  max(i.amount_total) AS largest
  FROM account_move i JOIN res_partner p ON p.id=i.partner_id
  WHERE i.move_type='out_invoice' AND i.state='posted' AND p.ref='CU-01' GROUP BY 1 ORDER BY 1;
SELECT w.name AS warehouse,p.default_code AS sku,sum(q.quantity) AS quantity,
  sum(q.reserved_quantity) AS held,sum(q.quantity-q.reserved_quantity) AS free
  FROM stock_quant q JOIN stock_warehouse w ON w.lot_stock_id=q.location_id
  JOIN product_product p ON p.id=q.product_id GROUP BY 1,2 ORDER BY 1,2;
SELECT src.usage, dst.usage, count(DISTINCT m.picking_id) AS documents,count(*) AS lines
  FROM stock_move m JOIN stock_location src ON m.location_id=src.id JOIN stock_location dst
  ON m.location_dest_id=dst.id WHERE m.state='done' GROUP BY 1,2 ORDER BY 1,2;
SELECT count(*) AS inconsistencies FROM sale_order sa
  JOIN account_move am ON am.invoice_origin=sa.name
  LEFT JOIN stock_picking p ON p.origin=sa.name
  WHERE am.move_type='out_invoice' AND (sa.amount_total <> am.amount_total
    OR p.date_done::date IS DISTINCT FROM am.invoice_date OR p.state IS DISTINCT FROM 'done');
SELECT count(*) AS bill_mismatches FROM purchase_order po
  LEFT JOIN account_move b ON b.invoice_origin=po.name AND b.move_type='in_invoice'
  WHERE po.amount_total IS DISTINCT FROM b.amount_total OR b.state IS DISTINCT FROM 'posted';
COMMIT;
