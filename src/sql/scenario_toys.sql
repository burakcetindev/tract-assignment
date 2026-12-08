SELECT t.finisher_id, t.toy_id, t.toy_name, t.annual_retail_value_cents, t.annual_units,
       d.selected_links
FROM direct_links AS d
JOIN toy_risk AS t ON t.snapshot_date = :day AND t.finisher_id = d.finisher_id AND t.toy_id = d.toy_id
WHERE :finisher IS NULL OR t.finisher_id = :finisher
ORDER BY t.annual_retail_value_cents DESC, t.finisher_id, t.toy_id
LIMIT 8;
