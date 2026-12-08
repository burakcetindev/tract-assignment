WITH direct_links AS (
    SELECT finisher_id, toy_id, COUNT(*) AS selected_links
    FROM toy_supplier
    WHERE snapshot_date = :day AND supplier_id IN (SELECT value FROM json_each(:suppliers))
      AND (:finisher IS NULL OR finisher_id = :finisher)
    GROUP BY finisher_id, toy_id
)
SELECT t.finisher_id, t.toy_id, t.toy_name, t.annual_retail_value_cents, t.annual_units,
       d.selected_links
FROM direct_links AS d
JOIN toy_risk AS t ON t.snapshot_date = :day AND t.finisher_id = d.finisher_id AND t.toy_id = d.toy_id
ORDER BY t.annual_retail_value_cents DESC, t.finisher_id, t.toy_id
LIMIT 8;
