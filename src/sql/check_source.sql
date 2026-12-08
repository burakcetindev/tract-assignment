SELECT 'operational snapshot is empty' WHERE
    NOT EXISTS (SELECT 1 FROM suppliers) OR NOT EXISTS (SELECT 1 FROM toys)
    OR NOT EXISTS (SELECT 1 FROM parts) OR NOT EXISTS (SELECT 1 FROM factories)
UNION ALL
SELECT 'BOM references a missing toy or part' WHERE EXISTS (
    SELECT toy_id FROM bill_of_materials EXCEPT SELECT toy_id FROM toys
) OR EXISTS (
    SELECT part_id FROM bill_of_materials EXCEPT SELECT part_id FROM parts
)
UNION ALL
SELECT 'at least one toy has no BOM' WHERE EXISTS (
    SELECT toy_id FROM toys EXCEPT SELECT toy_id FROM bill_of_materials
);
