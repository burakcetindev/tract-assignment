SELECT 'supplier grain or row count changed' WHERE
    (SELECT COUNT(*) FROM supplier_risk WHERE snapshot_date = (SELECT day FROM run_context)) !=
    (SELECT COUNT(*) FROM suppliers)
UNION ALL
SELECT 'toy grain, mapping, or annual retail value failed reconciliation' WHERE EXISTS (
    SELECT 1 FROM (
        SELECT COUNT(*) AS rows, SUM(annual_retail_value_cents) AS value, MIN(supplier_count) AS links
        FROM toy_risk WHERE snapshot_date = (SELECT day FROM run_context)
    ) AS actual
    CROSS JOIN (
        SELECT COUNT(*) AS rows, SUM(units_per_year * retail_price_cents) AS value FROM toys
    ) AS expected
    WHERE actual.rows != expected.rows OR actual.value != expected.value OR actual.links < 1
)
UNION ALL
SELECT 'no usable factory evidence across the portfolio'
WHERE (SELECT labour_configured FROM batch WHERE snapshot_date = (SELECT day FROM run_context))
AND NOT EXISTS (
    SELECT 1 FROM factory_risk WHERE snapshot_date = (SELECT day FROM run_context)
        AND score IS NOT NULL
);
