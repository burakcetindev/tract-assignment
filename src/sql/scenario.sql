WITH direct_links AS (
    SELECT finisher_id, toy_id, COUNT(*) AS selected_links
    FROM toy_supplier
    WHERE snapshot_date = :day AND supplier_id IN (SELECT value FROM json_each(:suppliers))
    GROUP BY finisher_id, toy_id
), affected_finishers AS (
    SELECT DISTINCT finisher_id FROM direct_links
)
SELECT t.finisher_id,
       COUNT(d.toy_id) AS direct_toys,
       COUNT(CASE WHEN d.selected_links > 1 THEN 1 END) AS shared_toys,
       COUNT(*) AS order_hold_toys,
       SUM(CASE WHEN d.toy_id IS NOT NULL THEN t.annual_units ELSE 0 END) AS direct_units,
       SUM(t.annual_units) AS order_hold_units,
       SUM(CASE WHEN d.toy_id IS NOT NULL THEN t.annual_retail_value_cents ELSE 0 END) AS direct_value_cents,
       SUM(t.annual_retail_value_cents) AS order_hold_value_cents
FROM affected_finishers AS f
JOIN toy_risk AS t ON t.snapshot_date = :day AND t.finisher_id = f.finisher_id
LEFT JOIN direct_links AS d ON d.finisher_id = t.finisher_id AND d.toy_id = t.toy_id
GROUP BY t.finisher_id
ORDER BY direct_value_cents DESC, t.finisher_id;
