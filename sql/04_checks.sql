-- Data-quality checks. Every row should show duplicate_keys = 0.
SELECT 'orders' AS table_name, COUNT(*) AS row_count, COUNT(DISTINCT _key) AS distinct_keys,
       COUNT(*) - COUNT(DISTINCT _key) AS duplicate_keys FROM `{project}.{raw}.orders`
UNION ALL
SELECT 'order_line_items', COUNT(*), COUNT(DISTINCT _key), COUNT(*) - COUNT(DISTINCT _key) FROM `{project}.{raw}.order_line_items`
UNION ALL
SELECT 'customers', COUNT(*), COUNT(DISTINCT _key), COUNT(*) - COUNT(DISTINCT _key) FROM `{project}.{raw}.customers`
UNION ALL
SELECT 'products', COUNT(*), COUNT(DISTINCT _key), COUNT(*) - COUNT(DISTINCT _key) FROM `{project}.{raw}.products`
UNION ALL
SELECT 'export_orders', COUNT(*), COUNT(DISTINCT _key), COUNT(*) - COUNT(DISTINCT _key) FROM `{project}.{raw}.export_orders`
UNION ALL
-- Referential check: line items whose order is missing.
SELECT 'orphan_line_items', COUNT(*), NULL, NULL
FROM `{project}.{raw}.order_line_items` l
LEFT JOIN `{project}.{raw}.orders` o USING (order_id) WHERE o.order_id IS NULL;
