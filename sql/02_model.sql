-- Star schema: fct_orders, fct_order_lines, dim_customers, dim_products.
-- Cancelled orders are excluded from facts.

CREATE OR REPLACE VIEW `{project}.{model}.fct_orders` AS
SELECT
  o.*,
  ROW_NUMBER() OVER (PARTITION BY o.customer_id ORDER BY o.processed_at, o.order_id) AS customer_order_seq,
  IF(ROW_NUMBER() OVER (PARTITION BY o.customer_id ORDER BY o.processed_at, o.order_id) = 1,
     'New', 'Returning') AS customer_type
FROM `{project}.{model}.stg_orders` o
WHERE o.cancelled_at IS NULL;

CREATE OR REPLACE VIEW `{project}.{model}.fct_order_lines` AS
SELECT
  l.*,
  o.order_date,
  o.customer_id,
  o.customer_type,
  COALESCE(p.product_title, l.title) AS product_title,
  p.product_type
FROM `{project}.{model}.stg_order_line_items` l
JOIN `{project}.{model}.fct_orders` o USING (order_id)
LEFT JOIN `{project}.{model}.stg_products` p USING (product_id);

CREATE OR REPLACE VIEW `{project}.{model}.dim_customers` AS
SELECT
  c.customer_id, c.customer_name, c.city, c.province, c.country, c.created_at,
  COUNT(o.order_id)   AS orders,
  SUM(o.total_price)  AS lifetime_revenue,
  MIN(o.order_date)   AS first_order_date,
  MAX(o.order_date)   AS last_order_date,
  COUNT(o.order_id) >= 2 AS is_repeat_customer
FROM `{project}.{model}.stg_customers` c
LEFT JOIN `{project}.{model}.fct_orders` o USING (customer_id)
GROUP BY 1, 2, 3, 4, 5, 6;

CREATE OR REPLACE VIEW `{project}.{model}.dim_products` AS
SELECT * FROM `{project}.{model}.stg_products`;
