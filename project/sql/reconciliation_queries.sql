-- =============================================================================
-- MaintTrack - reconciliation query library (SQLite dialect)
-- Each block is delimited by "-- name:" and executed by maintrack.reconcile.sql.
-- =============================================================================

-- name: asset_missing_in_cmms
-- description: Assets present in the engineering register but absent from the CMMS
SELECT r.asset_id,
       r.asset_name,
       r.asset_type,
       r.site,
       r.criticality,
       r.status
FROM equipment_register r
LEFT JOIN equipment_cmms c ON c.asset_id = r.asset_id
WHERE c.asset_id IS NULL
ORDER BY r.asset_id;

-- name: asset_missing_in_register
-- description: Assets present in the CMMS but absent from the engineering register
SELECT c.asset_id,
       c.asset_name,
       c.asset_type,
       c.site_code,
       c.criticality,
       c.status
FROM equipment_cmms c
LEFT JOIN equipment_register r ON r.asset_id = c.asset_id
WHERE r.asset_id IS NULL
ORDER BY c.asset_id;

-- name: asset_attribute_conflicts
-- description: Core attributes that disagree between register and CMMS
SELECT * FROM (
    SELECT r.asset_id, 'criticality' AS field, r.criticality AS register_value, c.criticality AS cmms_value
    FROM equipment_register r JOIN equipment_cmms c ON c.asset_id = r.asset_id
    WHERE r.criticality IS NOT NULL AND c.criticality IS NOT NULL AND r.criticality <> c.criticality
    UNION ALL
    SELECT r.asset_id, 'status', r.status, c.status
    FROM equipment_register r JOIN equipment_cmms c ON c.asset_id = r.asset_id
    WHERE r.status IS NOT NULL AND c.status IS NOT NULL AND r.status <> c.status
    UNION ALL
    SELECT r.asset_id, 'manufacturer', r.manufacturer, c.manufacturer
    FROM equipment_register r JOIN equipment_cmms c ON c.asset_id = r.asset_id
    WHERE r.manufacturer IS NOT NULL AND c.manufacturer IS NOT NULL
      AND LOWER(TRIM(r.manufacturer)) <> LOWER(TRIM(c.manufacturer))
    UNION ALL
    SELECT r.asset_id, 'install_date', r.install_date, c.install_date
    FROM equipment_register r JOIN equipment_cmms c ON c.asset_id = r.asset_id
    WHERE r.install_date IS NOT NULL AND c.install_date IS NOT NULL AND r.install_date <> c.install_date
)
ORDER BY asset_id, field;

-- name: duplicate_asset_records
-- description: Asset tags that appear more than once in the raw register
SELECT asset_id, COUNT(*) AS occurrences
FROM equipment_register_raw
GROUP BY asset_id
HAVING COUNT(*) > 1
ORDER BY asset_id;

-- name: orphan_work_orders
-- description: Work orders referencing an asset tag that is absent from the reconciled master
SELECT w.wo_id, w.asset_id, w.wo_type, w.status, w.created_date
FROM work_orders w
LEFT JOIN equipment_master m ON m.asset_id = w.asset_id
WHERE w.asset_id IS NOT NULL AND w.tag_valid = 1 AND m.asset_id IS NULL
ORDER BY w.wo_id;

-- name: duplicate_work_order_ids
-- description: Work-order identifiers that occur more than once
SELECT wo_id, COUNT(*) AS occurrences
FROM work_orders
GROUP BY wo_id
HAVING COUNT(*) > 1
ORDER BY wo_id;

-- name: legacy_work_orders_not_migrated
-- description: Legacy work orders with no counterpart in the CMMS
SELECT l.wo_id, l.asset_id, l.wo_type, l.status, l.created_date, l.cost
FROM work_orders_legacy l
LEFT JOIN work_orders w ON w.wo_id = l.wo_id
WHERE w.wo_id IS NULL
ORDER BY l.wo_id;

-- name: work_order_attribute_conflicts
-- description: Migrated work orders whose attributes changed between legacy and CMMS
WITH legacy AS (
    SELECT * FROM work_orders_legacy WHERE rowid IN (SELECT MIN(rowid) FROM work_orders_legacy GROUP BY wo_id)
),
cmms AS (
    SELECT * FROM work_orders WHERE rowid IN (SELECT MIN(rowid) FROM work_orders GROUP BY wo_id)
)
SELECT * FROM (
    SELECT l.wo_id, 'status' AS field, l.status AS legacy_value, w.status AS cmms_value
    FROM legacy l JOIN cmms w ON w.wo_id = l.wo_id
    WHERE l.status IS NOT NULL AND w.status IS NOT NULL AND l.status <> w.status
    UNION ALL
    SELECT l.wo_id, 'cost', CAST(l.cost AS TEXT), CAST(w.cost AS TEXT)
    FROM legacy l JOIN cmms w ON w.wo_id = l.wo_id
    WHERE l.cost IS NOT NULL AND w.cost IS NOT NULL AND ABS(l.cost - w.cost) > 0.01
    UNION ALL
    SELECT l.wo_id, 'completed_date', l.completed_date, w.completed_date
    FROM legacy l JOIN cmms w ON w.wo_id = l.wo_id
    WHERE l.completed_date IS NOT NULL AND w.completed_date IS NOT NULL
      AND l.completed_date <> w.completed_date
)
ORDER BY wo_id, field;

-- name: pm_tasks_not_in_library
-- description: PM plan tasks with no definition in the controlled scope documents
SELECT DISTINCT p.task_id, p.asset_id, m.asset_type
FROM pm_plan p
JOIN equipment_master m ON m.asset_id = p.asset_id
LEFT JOIN task_library t ON t.task_id = p.task_id
WHERE t.task_id IS NULL
  AND m.asset_type IN (SELECT DISTINCT asset_type FROM task_library)
ORDER BY p.task_id;

-- name: pm_frequency_conflicts
-- description: PM plan intervals that differ from the controlled scope document
SELECT p.task_id,
       p.frequency AS plan_frequency,
       t.frequency AS document_frequency
FROM (SELECT DISTINCT task_id, frequency FROM pm_plan) p
JOIN task_library t ON t.task_id = p.task_id
WHERE p.frequency <> t.frequency
ORDER BY p.task_id;

-- name: scope_coverage_gaps
-- description: Asset classes with preventive work but no controlled scope document
SELECT DISTINCT m.asset_type, COUNT(p.pm_id) AS planned_tasks
FROM pm_plan p
JOIN equipment_master m ON m.asset_id = p.asset_id
WHERE m.asset_type NOT IN (SELECT DISTINCT asset_type FROM task_library)
GROUP BY m.asset_type
ORDER BY m.asset_type;
