-- =============================================================================
-- MaintTrack - reliability and bottleneck query library (SQLite dialect)
-- Parameter :as_of is the data cut-off date supplied by the pipeline.
-- =============================================================================

-- name: failure_pareto
-- description: Corrective failures by failure code, ranked for Pareto analysis
SELECT failure_code,
       COUNT(*) AS failures,
       ROUND(SUM(downtime_hours), 1) AS downtime_hours,
       ROUND(SUM(cost), 0) AS cost,
       ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 1) AS share_pct,
       ROUND(100.0 * SUM(COUNT(*)) OVER (ORDER BY COUNT(*) DESC) / SUM(COUNT(*)) OVER (), 1) AS cumulative_pct
FROM work_orders
WHERE wo_type IN ('CM', 'EM')
  AND status = 'COMPLETED'
  AND failure_code IS NOT NULL
  AND failure_code <> 'N/A'
  AND COALESCE(record_status, 'VALID') <> 'QUARANTINED'
GROUP BY failure_code
ORDER BY failures DESC;

-- name: repeat_failures
-- description: Failures repeated on the same asset and failure code within 30 days
WITH failure_events AS (
    SELECT wo_id,
           asset_id,
           failure_code,
           completed_date,
           LAG(completed_date) OVER (PARTITION BY asset_id, failure_code ORDER BY completed_date) AS previous_date
    FROM work_orders
    WHERE wo_type IN ('CM', 'EM')
      AND status = 'COMPLETED'
      AND failure_code IS NOT NULL
      AND failure_code <> 'N/A'
      AND completed_date IS NOT NULL
      AND COALESCE(record_status, 'VALID') <> 'QUARANTINED'
)
SELECT wo_id,
       asset_id,
       failure_code,
       previous_date,
       completed_date,
       CAST(julianday(completed_date) - julianday(previous_date) AS INTEGER) AS gap_days
FROM failure_events
WHERE previous_date IS NOT NULL
  AND julianday(completed_date) - julianday(previous_date) <= 30
ORDER BY asset_id, failure_code, completed_date;

-- name: backlog_ageing
-- description: Open work orders bucketed by age and priority
WITH open_orders AS (
    SELECT wo_id,
           priority,
           CAST(julianday(:as_of) - julianday(created_date) AS INTEGER) AS age_days
    FROM work_orders
    WHERE status IN ('OPEN', 'IN_PROGRESS', 'ON_HOLD')
      AND completed_date IS NULL
      AND created_date IS NOT NULL
      AND COALESCE(record_status, 'VALID') <> 'QUARANTINED'
)
SELECT CASE
           WHEN age_days <= 7 THEN '0-7'
           WHEN age_days <= 30 THEN '8-30'
           WHEN age_days <= 90 THEN '31-90'
           ELSE '90+'
       END AS age_bucket,
       priority,
       COUNT(*) AS count
FROM open_orders
GROUP BY age_bucket, priority
ORDER BY CASE age_bucket WHEN '0-7' THEN 1 WHEN '8-30' THEN 2 WHEN '31-90' THEN 3 ELSE 4 END, priority;

-- name: pm_compliance_by_crew
-- description: Preventive maintenance on-time completion rate by crew
SELECT crew,
       COUNT(*) AS due,
       SUM(CASE WHEN completed_date IS NOT NULL
                 AND julianday(completed_date) <= julianday(due_date) + 7 THEN 1 ELSE 0 END) AS on_time,
       SUM(CASE WHEN completed_date IS NOT NULL
                 AND julianday(completed_date) > julianday(due_date) + 7 THEN 1 ELSE 0 END) AS late,
       SUM(CASE WHEN completed_date IS NULL THEN 1 ELSE 0 END) AS missed,
       ROUND(100.0 * SUM(CASE WHEN completed_date IS NOT NULL
                 AND julianday(completed_date) <= julianday(due_date) + 7 THEN 1 ELSE 0 END) / COUNT(*), 1) AS compliance_pct
FROM pm_plan
WHERE due_date IS NOT NULL AND due_date <= :as_of
GROUP BY crew
ORDER BY compliance_pct;

-- name: mtbf_by_asset
-- description: MTBF and downtime per in-service asset over the pipeline observation window
WITH failures AS (
    SELECT asset_id, COUNT(*) AS failure_count, SUM(COALESCE(downtime_hours, 0)) AS downtime_hours
    FROM work_orders
    WHERE wo_type IN ('CM', 'EM')
      AND status = 'COMPLETED'
      AND COALESCE(record_status, 'VALID') <> 'QUARANTINED'
    GROUP BY asset_id
)
SELECT m.asset_id,
       m.asset_type,
       m.criticality,
       COALESCE(f.failure_count, 0) AS failures,
       ROUND(COALESCE(f.downtime_hours, 0), 1) AS downtime_hours,
       CASE WHEN COALESCE(f.failure_count, 0) = 0 THEN NULL
            ELSE ROUND(((julianday(:as_of) - julianday(:window_start)) * 24
                        - COALESCE(f.downtime_hours, 0)) / f.failure_count, 0)
       END AS mtbf_hours,
       CASE WHEN COALESCE(f.failure_count, 0) = 0 THEN NULL
            ELSE ROUND(COALESCE(f.downtime_hours, 0) / f.failure_count, 2)
       END AS mttr_hours
FROM equipment_master m
LEFT JOIN failures f ON f.asset_id = m.asset_id
WHERE m.status = 'IN_SERVICE'
ORDER BY failures DESC, downtime_hours DESC
LIMIT 30;

-- name: technician_workload
-- description: Completed labour hours and open workload by technician
SELECT w.technician,
       SUM(CASE WHEN w.completed_date IS NOT NULL THEN 1 ELSE 0 END) AS completed_wos,
       ROUND(SUM(CASE WHEN w.completed_date IS NOT NULL THEN COALESCE(w.labor_hours, 0) ELSE 0 END), 1) AS labor_hours,
       SUM(CASE WHEN w.completed_date IS NULL THEN 1 ELSE 0 END) AS open_wos
FROM work_orders w
WHERE w.technician IS NOT NULL
  AND COALESCE(w.record_status, 'VALID') <> 'QUARANTINED'
GROUP BY w.technician
ORDER BY labor_hours DESC;

-- name: monthly_throughput
-- description: Work orders created and completed per calendar month
SELECT substr(created_date, 1, 7) AS month,
       COUNT(*) AS created,
       SUM(CASE WHEN completed_date IS NOT NULL THEN 1 ELSE 0 END) AS completed
FROM work_orders
WHERE created_date IS NOT NULL
  AND COALESCE(record_status, 'VALID') <> 'QUARANTINED'
GROUP BY month
ORDER BY month;

-- name: cost_by_asset_type
-- description: Maintenance spend and downtime by asset class (orphan work orders kept as Unassigned)
SELECT COALESCE(m.asset_type, 'Unassigned') AS asset_type,
       COUNT(w.wo_id) AS work_orders,
       ROUND(SUM(COALESCE(w.cost, 0)), 2) AS total_cost,
       ROUND(SUM(COALESCE(w.downtime_hours, 0)), 1) AS downtime_hours
FROM work_orders w
LEFT JOIN equipment_master m ON m.asset_id = w.asset_id
WHERE COALESCE(w.record_status, 'VALID') <> 'QUARANTINED'
GROUP BY COALESCE(m.asset_type, 'Unassigned')
ORDER BY total_cost DESC;
