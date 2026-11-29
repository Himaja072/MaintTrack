-- MaintTrack analytical schema (SQLite dialect).
-- Loaded in-memory by maintrack.reconcile.sql; retained here as executable documentation.

CREATE TABLE IF NOT EXISTS equipment_master (
    asset_id          TEXT PRIMARY KEY,
    asset_name        TEXT,
    asset_type        TEXT,
    site              TEXT,
    site_code         TEXT,
    area              TEXT,
    manufacturer      TEXT,
    model             TEXT,
    install_date      TEXT,
    criticality       TEXT,
    status            TEXT,
    parent_asset_id   TEXT,
    last_updated      TEXT,
    in_register       INTEGER,
    in_cmms           INTEGER,
    match_confidence  REAL,
    record_status     TEXT
);

CREATE TABLE IF NOT EXISTS equipment_register (
    asset_id        TEXT PRIMARY KEY,
    asset_name      TEXT,
    asset_type      TEXT,
    site            TEXT,
    site_code       TEXT,
    area            TEXT,
    manufacturer    TEXT,
    model           TEXT,
    install_date    TEXT,
    criticality     TEXT,
    status          TEXT,
    last_updated    TEXT
);

CREATE TABLE IF NOT EXISTS equipment_register_raw (
    asset_id        TEXT,
    asset_name      TEXT,
    asset_type      TEXT,
    site            TEXT,
    manufacturer    TEXT,
    install_date    TEXT,
    criticality     TEXT,
    status          TEXT
);

CREATE TABLE IF NOT EXISTS equipment_cmms (
    asset_id        TEXT PRIMARY KEY,
    asset_name      TEXT,
    asset_type      TEXT,
    site_code       TEXT,
    manufacturer    TEXT,
    model           TEXT,
    install_date    TEXT,
    criticality     TEXT,
    status          TEXT,
    last_updated    TEXT
);

CREATE TABLE IF NOT EXISTS work_orders (
    wo_id           TEXT,
    asset_id        TEXT,
    wo_type         TEXT,
    priority        TEXT,
    status          TEXT,
    description     TEXT,
    failure_code    TEXT,
    created_date    TEXT,
    scheduled_date  TEXT,
    started_date    TEXT,
    completed_date  TEXT,
    labor_hours     REAL,
    downtime_hours  REAL,
    cost            REAL,
    technician      TEXT,
    source_ref      TEXT,
    record_status   TEXT
);

CREATE TABLE IF NOT EXISTS work_orders_legacy (
    wo_id           TEXT,
    asset_id        TEXT,
    wo_type         TEXT,
    priority        TEXT,
    status          TEXT,
    failure_code    TEXT,
    created_date    TEXT,
    completed_date  TEXT,
    labor_hours     REAL,
    downtime_hours  REAL,
    cost            REAL,
    technician      TEXT
);

CREATE TABLE IF NOT EXISTS pm_plan (
    pm_id           TEXT,
    asset_id        TEXT,
    task_id         TEXT,
    frequency       TEXT,
    due_date        TEXT,
    completed_date  TEXT,
    status          TEXT,
    crew            TEXT,
    scope_revision  TEXT,
    procedure_ref   TEXT
);

CREATE TABLE IF NOT EXISTS task_library (
    task_id         TEXT PRIMARY KEY,
    asset_type      TEXT,
    task_name       TEXT,
    frequency       TEXT,
    estimated_hours REAL,
    procedure_ref   TEXT,
    source_document TEXT,
    revision        TEXT
);

CREATE INDEX IF NOT EXISTS idx_wo_asset   ON work_orders(asset_id);
CREATE INDEX IF NOT EXISTS idx_wo_status  ON work_orders(status);
CREATE INDEX IF NOT EXISTS idx_pm_task    ON pm_plan(task_id);
CREATE INDEX IF NOT EXISTS idx_pm_asset   ON pm_plan(asset_id);
