CREATE TEMP TABLE toy_valuation AS
SELECT finisher_id, toy_id, toy_name, units_per_year,
       units_per_year * retail_price_cents AS annual_retail_value_cents
FROM toys;
CREATE UNIQUE INDEX toy_valuation_variant ON toy_valuation (finisher_id, toy_id);

CREATE TEMP TABLE toy_supplier_key AS
SELECT DISTINCT t.finisher_id, t.toy_id, p.supplier_id
FROM toys AS t
JOIN bill_of_materials AS b ON b.toy_id = t.toy_id
JOIN parts AS p ON p.part_id = b.part_id;
CREATE INDEX toy_supplier_key_supplier ON toy_supplier_key (supplier_id);
CREATE INDEX toy_supplier_key_toy ON toy_supplier_key (finisher_id, toy_id);

INSERT INTO factory_risk (
    snapshot_date, factory_id, supplier_id, score, labour_score, labour_refreshed_on, inspection_id
)
WITH ranked_inspection AS (
    SELECT inspection_id, factory_id, outcome,
           ROW_NUMBER() OVER (
               PARTITION BY factory_id ORDER BY inspected_on DESC,
               CASE outcome WHEN 'confirmed' THEN 3 WHEN 'suspected' THEN 2 ELSE 1 END DESC,
               inspection_id
           ) AS position
    FROM inspection
    WHERE inspected_on BETWEEN date((SELECT day FROM run_context), '-365 days')
                          AND (SELECT day FROM run_context)
), evidence AS (
    SELECT f.factory_id, f.supplier_id, l.refreshed_on, i.inspection_id,
           CASE WHEN l.refreshed_on BETWEEN date(c.day, '-450 days') AND c.day
                THEN CAST(ROUND(l.prevalence / 10.0) AS INTEGER) END AS labour_score,
           CASE i.outcome WHEN 'confirmed' THEN 100 WHEN 'suspected' THEN 70 END AS inspection_score
    FROM factories AS f CROSS JOIN run_context AS c
    LEFT JOIN factory_address AS a ON a.factory_id = f.factory_id
    LEFT JOIN labour_cache AS l ON l.address = a.address AND l.status != 'unmatched'
        AND EXISTS (SELECT 1 FROM batch WHERE snapshot_date = c.day AND labour_configured = 1)
    LEFT JOIN ranked_inspection AS i ON i.factory_id = f.factory_id AND i.position = 1
)
SELECT c.day, e.factory_id, e.supplier_id,
       CASE WHEN e.labour_score IS NULL THEN e.inspection_score
            WHEN e.inspection_score IS NULL THEN e.labour_score
            ELSE MAX(e.labour_score, e.inspection_score) END,
       e.labour_score, e.refreshed_on, e.inspection_id
FROM evidence AS e CROSS JOIN run_context AS c;

INSERT INTO supplier_risk (
    snapshot_date, supplier_id, supplier_name, score, flagged, factory_count,
    scored_factories, exposed_toys, annual_units_exposed, annual_retail_value_cents,
    exposed_finishers, finisher_hold_value_cents
)
WITH rollup AS (
    SELECT supplier_id, MAX(score) AS score, COUNT(*) AS factories, COUNT(score) AS scored
    FROM factory_risk
    WHERE snapshot_date = (SELECT day FROM run_context)
    GROUP BY supplier_id
), scenario AS (
    SELECT b.supplier_id, COUNT(*) AS toys, SUM(t.units_per_year) AS units,
           SUM(t.annual_retail_value_cents) AS value_cents
    FROM toy_supplier_key AS b JOIN toy_valuation AS t
        ON t.finisher_id = b.finisher_id AND t.toy_id = b.toy_id
    GROUP BY b.supplier_id
), finisher_portfolio AS (
    SELECT finisher_id, SUM(annual_retail_value_cents) AS value_cents
    FROM toy_valuation GROUP BY finisher_id
), affected_finishers AS (
    SELECT DISTINCT supplier_id, finisher_id FROM toy_supplier_key
), order_hold AS (
    SELECT a.supplier_id, COUNT(*) AS finishers, SUM(p.value_cents) AS value_cents
    FROM affected_finishers AS a JOIN finisher_portfolio AS p ON p.finisher_id = a.finisher_id
    GROUP BY a.supplier_id
)
SELECT c.day, s.supplier_id, s.supplier_name,
       CASE WHEN flag.supplier_id IS NOT NULL THEN 100 ELSE r.score END,
       flag.supplier_id IS NOT NULL, COALESCE(r.factories, 0), COALESCE(r.scored, 0),
       COALESCE(e.toys, 0), COALESCE(e.units, 0), COALESCE(e.value_cents, 0),
       COALESCE(h.finishers, 0), COALESCE(h.value_cents, 0)
FROM suppliers AS s CROSS JOIN run_context AS c
LEFT JOIN supplier_flags AS flag ON flag.supplier_id = s.supplier_id
LEFT JOIN rollup AS r ON r.supplier_id = s.supplier_id
LEFT JOIN scenario AS e ON e.supplier_id = s.supplier_id
LEFT JOIN order_hold AS h ON h.supplier_id = s.supplier_id;

INSERT INTO toy_risk (
    snapshot_date, finisher_id, toy_id, toy_name, score, supplier_count,
    unknown_suppliers, flagged_suppliers, elevated_suppliers, annual_units, annual_retail_value_cents
)
WITH rollup AS (
    SELECT b.finisher_id, b.toy_id, MAX(s.score) AS score, COUNT(*) AS supplier_count,
           COUNT(*) - COUNT(s.score) AS unknown_suppliers, SUM(s.flagged) AS flagged_suppliers,
           COUNT(CASE WHEN s.score >= 70 THEN 1 END) AS elevated_suppliers
    FROM toy_supplier_key AS b JOIN supplier_risk AS s
        ON s.supplier_id = b.supplier_id AND s.snapshot_date = (SELECT day FROM run_context)
    GROUP BY b.finisher_id, b.toy_id
)
SELECT c.day, t.finisher_id, t.toy_id, t.toy_name, r.score, COALESCE(r.supplier_count, 0),
       COALESCE(r.unknown_suppliers, 0), COALESCE(r.flagged_suppliers, 0),
       COALESCE(r.elevated_suppliers, 0), t.units_per_year, t.annual_retail_value_cents
FROM toy_valuation AS t CROSS JOIN run_context AS c
LEFT JOIN rollup AS r ON r.finisher_id = t.finisher_id AND r.toy_id = t.toy_id;

INSERT INTO toy_supplier (snapshot_date, finisher_id, toy_id, supplier_id)
SELECT c.day, b.finisher_id, b.toy_id, b.supplier_id
FROM toy_supplier_key AS b CROSS JOIN run_context AS c;
