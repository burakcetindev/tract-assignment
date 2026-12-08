WITH direct_links AS (
    SELECT finisher_id, toy_id, COUNT(*) AS selected_links
    FROM toy_supplier
    WHERE snapshot_date = :day AND supplier_id IN (SELECT value FROM json_each(:suppliers))
    GROUP BY finisher_id, toy_id
)
