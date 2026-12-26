-- Staging views: cast the all-STRING raw tables into proper types. One row per business key.

CREATE OR REPLACE VIEW `{project}.{model}.stg_orders` AS
SELECT
  order_id,
  order_name,
  TIMESTAMP(created_at)                        AS created_at,
  TIMESTAMP(processed_at)                      AS processed_at,
  DATE(TIMESTAMP(processed_at), 'Asia/Kolkata') AS order_date,
  TIMESTAMP(updated_at)                        AS updated_at,
  TIMESTAMP(cancelled_at)                      AS cancelled_at,
  customer_id,
  financial_status,
  fulfillment_status,
  currency,
  SAFE_CAST(subtotal_price  AS NUMERIC) AS subtotal_price,
  SAFE_CAST(total_discounts AS NUMERIC) AS total_discounts,
  SAFE_CAST(total_tax       AS NUMERIC) AS total_tax,
  SAFE_CAST(total_price     AS NUMERIC) AS total_price,
  SAFE_CAST(line_item_count AS INT64)   AS line_item_count,
  tags
FROM `{project}.{raw}.orders`;

CREATE OR REPLACE VIEW `{project}.{model}.stg_order_line_items` AS
SELECT
  line_item_id,
  order_id,
  product_id,
  variant_id,
  title,
  sku,
  SAFE_CAST(quantity   AS INT64)   AS quantity,
  SAFE_CAST(unit_price AS NUMERIC) AS unit_price,
  SAFE_CAST(line_total AS NUMERIC) AS line_total
FROM `{project}.{raw}.order_line_items`;

CREATE OR REPLACE VIEW `{project}.{model}.stg_customers` AS
SELECT
  customer_id,
  CONCAT(COALESCE(first_name, ''), ' ', COALESCE(last_name, '')) AS customer_name,
  city, province, country,
  TIMESTAMP(created_at) AS created_at,
  TIMESTAMP(updated_at) AS updated_at,
  SAFE_CAST(number_of_orders AS INT64)  AS shopify_number_of_orders,
  SAFE_CAST(amount_spent AS NUMERIC)    AS shopify_amount_spent
FROM `{project}.{raw}.customers`;

CREATE OR REPLACE VIEW `{project}.{model}.stg_products` AS
SELECT
  product_id, variant_id, title AS product_title, product_type, vendor, status, sku,
  SAFE_CAST(price AS NUMERIC) AS price,
  TIMESTAMP(created_at) AS created_at,
  TIMESTAMP(updated_at) AS updated_at
FROM `{project}.{raw}.products`;
