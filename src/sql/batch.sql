INSERT INTO batch (
    snapshot_date, published_at, factory_count, missing_address_count, labour_configured, labour_unavailable_count,
    labour_unmatched_count, inspection_file_count, inspection_reject_count, latest_inspection_date
)
SELECT :day, :published_at, (SELECT COUNT(*) FROM factories),
       (SELECT COUNT(*) FROM factories) - COUNT(a.factory_id),
       :labour_configured,
       COUNT(CASE WHEN :labour_configured AND (l.status = 'unavailable' OR l.status IS NULL) THEN 1 END),
       COUNT(CASE WHEN :labour_configured AND l.status = 'unmatched' THEN 1 END),
       (SELECT COUNT(*) FROM inspection_file), (SELECT COUNT(*) FROM inspection_reject),
       (SELECT MAX(inspected_on) FROM inspection)
FROM factory_address AS a LEFT JOIN labour_cache AS l ON l.address = a.address;
