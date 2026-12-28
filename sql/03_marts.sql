-- Dashboard-ready marts.

-- Revenue over time, AOV and new vs returning split per day.
CREATE OR REPLACE VIEW `{project}.{model}.mart_daily_sales` AS
SELECT
  order_date,
  COUNT(*)                                   AS orders,
  SUM(total_price)                           AS revenue,
  SAFE_DIVIDE(SUM(total_price), COUNT(*))    AS aov,
  COUNTIF(customer_type = 'New')             AS new_customer_orders,
  COUNTIF(customer_type = 'Returning')       AS returning_customer_orders,
  SUM(IF(customer_type = 'New', total_price, 0))       AS new_customer_revenue,
  SUM(IF(customer_type = 'Returning', total_price, 0)) AS returning_customer_revenue
FROM `{project}.{model}.fct_orders`
GROUP BY order_date;

-- Top products by revenue and units.
CREATE OR REPLACE VIEW `{project}.{model}.mart_top_products` AS
SELECT
  product_title,
  product_type,
  SUM(quantity)            AS units_sold,
  SUM(line_total)          AS revenue,
  COUNT(DISTINCT order_id) AS orders
FROM `{project}.{model}.fct_order_lines`
GROUP BY 1, 2;

-- One wide, line-item-grain view that feeds every dashboard chart (so one date filter drives all).
-- Looker Studio metrics on top of it:
--   Revenue = SUM(line_total) | Orders = COUNT_DISTINCT(order_id) | AOV = Revenue / Orders
--   Repeat-purchase rate = COUNT_DISTINCT(IF repeat customer) / COUNT_DISTINCT(customer_id)
CREATE OR REPLACE VIEW `{project}.{model}.dash_order_lines` AS
SELECT
  l.order_id,
  l.order_date,
  DATE_TRUNC(l.order_date, WEEK(MONDAY)) AS week_start,
  l.customer_id,
  l.customer_type,
  l.product_title,
  l.product_type,
  l.quantity,
  l.line_total,
  c.is_repeat_customer,
  IF(c.is_repeat_customer, l.customer_id, NULL) AS repeat_customer_id
FROM `{project}.{model}.fct_order_lines` l
LEFT JOIN `{project}.{model}.dim_customers` c USING (customer_id);

-- Headline KPIs (single row).
CREATE OR REPLACE VIEW `{project}.{model}.mart_kpis` AS
WITH c AS (
  SELECT customer_id, COUNT(*) AS n FROM `{project}.{model}.fct_orders` GROUP BY 1
)
SELECT
  (SELECT SUM(total_price) FROM `{project}.{model}.fct_orders`)                          AS total_revenue,
  (SELECT COUNT(*) FROM `{project}.{model}.fct_orders`)                                  AS total_orders,
  (SELECT SAFE_DIVIDE(SUM(total_price), COUNT(*)) FROM `{project}.{model}.fct_orders`)   AS aov,
  (SELECT COUNT(*) FROM c)                                                               AS purchasing_customers,
  (SELECT COUNTIF(n >= 2) FROM c)                                                        AS repeat_customers,
  (SELECT SAFE_DIVIDE(COUNTIF(n >= 2), COUNT(*)) FROM c)                                 AS repeat_purchase_rate;
