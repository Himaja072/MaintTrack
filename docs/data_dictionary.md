# Data dictionary

Canonical model, source mappings and controlled vocabularies used by MaintTrack. The machine-readable version of this document is `data/raw/data_dictionary.json`, which the pipeline consumes and the workbook reproduces on its `Data Dictionary` sheet.

## Canonical datasets

| Dataset | Key | Description |
|---|---|---|
| `equipment_master` | `asset_id` | Golden asset record after cross-source reconciliation |
| `work_orders` | `wo_id` | Standardized maintenance work-order history |
| `pm_plan` | `pm_id` | Preventive maintenance schedule occurrences |
| `task_library` | `task_id` | Preventive task library extracted from O&M scope documents |

### `equipment_master`

*Golden asset record after cross-source reconciliation* — primary key `asset_id`

| Field |
|---|
| `asset_id` |
| `asset_name` |
| `asset_type` |
| `site` |
| `site_code` |
| `area` |
| `manufacturer` |
| `model` |
| `install_date` |
| `criticality` |
| `status` |
| `parent_asset_id` |
| `last_updated` |
| `record_status` |
| `match_confidence` |

### `work_orders`

*Standardized maintenance work-order history* — primary key `wo_id`

| Field |
|---|
| `wo_id` |
| `asset_id` |
| `wo_type` |
| `priority` |
| `status` |
| `description` |
| `failure_code` |
| `created_date` |
| `scheduled_date` |
| `started_date` |
| `completed_date` |
| `labor_hours` |
| `downtime_hours` |
| `cost` |
| `technician` |
| `source_ref` |
| `source_system` |
| `record_status` |

### `pm_plan`

*Preventive maintenance schedule occurrences* — primary key `pm_id`

| Field |
|---|
| `pm_id` |
| `asset_id` |
| `task_id` |
| `frequency` |
| `due_date` |
| `completed_date` |
| `status` |
| `crew` |
| `scope_rev` |
| `procedure_ref` |
| `source_system` |

### `task_library`

*Preventive task library extracted from O&M scope documents* — primary key `task_id`

| Field |
|---|
| `task_id` |
| `asset_type` |
| `task_name` |
| `frequency` |
| `estimated_hours` |
| `procedure_ref` |
| `source_document` |
| `revision` |

## Source systems

| Source | Role |
|---|---|
| `asset_register.xlsx` | Engineering asset register (metadata system of record) |
| `cmms.sqlite` | Computerized maintenance management system (equipment, work_orders, pm_plan) |
| `legacy_wo_history.csv` | Legacy work-order export, semicolon delimited, cp1252 |
| `scope_docs/*.docx` | O&M scope documents containing the preventive task library |

## Controlled vocabularies

Source systems express the same concepts differently. Each value below is normalised to the canonical token on the right; anything outside the list raises `DOM-001`.

### `criticality`

| Canonical | Accepted source values |
|---|---|
| `A` | `a`, `1`, `critical`, `high`, `very high` |
| `B` | `b`, `2`, `medium`, `moderate` |
| `C` | `c`, `3`, `low` |
| `D` | `d`, `4`, `non-critical`, `noncritical`, `lowest` |

### `priority`

| Canonical | Accepted source values |
|---|---|
| `P1` | `p1`, `1`, `emergency`, `urgent`, `critical` |
| `P2` | `p2`, `2`, `high` |
| `P3` | `p3`, `3`, `medium`, `normal`, `routine` |
| `P4` | `p4`, `4`, `low`, `planned` |

### `wo_status`

| Canonical | Accepted source values |
|---|---|
| `COMPLETED` | `completed`, `complete`, `closed`, `done`, `finish`, `finished` |
| `OPEN` | `open`, `new`, `requested` |
| `IN_PROGRESS` | `in progress`, `in-progress`, `wip`, `started` |
| `ON_HOLD` | `on hold`, `hold`, `waiting` |
| `CANCELLED` | `cancelled`, `canceled`, `void` |

### `wo_type`

| Canonical | Accepted source values |
|---|---|
| `PM` | `pm`, `preventive`, `preventative`, `planned` |
| `CM` | `cm`, `corrective`, `repair`, `breakdown` |
| `EM` | `em`, `emergency` |
| `PDM` | `pdm`, `predictive`, `condition` |
| `INSPECTION` | `inspection`, `insp`, `inspect` |
| `CALIBRATION` | `calibration`, `cal` |

### `asset_status`

| Canonical | Accepted source values |
|---|---|
| `IN_SERVICE` | `in service`, `inservice`, `operational`, `running`, `active`, `ins` |
| `STANDBY` | `standby`, `spare`, `idle`, `sby` |
| `UNDER_REPAIR` | `under repair`, `repair`, `in repair`, `rep` |
| `DECOMMISSIONED` | `decommissioned`, `retired`, `out of service`, `dec` |

### `asset_type`

| Canonical | Accepted source values |
|---|---|
| `Pump` | `pump`, `pumps`, `centrifugal pump` |
| `Compressor` | `compressor`, `compressors`, `air compressor`, `comp` |
| `Motor` | `motor`, `motors`, `electric motor` |
| `Valve` | `valve`, `valves`, `control valve` |
| `Heat Exchanger` | `heat exchanger`, `heat exchangers`, `hx` |
| `Conveyor` | `conveyor`, `conveyors`, `belt conveyor`, `conv` |
| `Chiller` | `chiller`, `chillers`, `water chiller`, `chil` |
| `Boiler` | `boiler`, `boilers`, `steam boiler`, `boil` |
| `Fan` | `fan`, `fans`, `blower` |
| `Agitator` | `agitator`, `agitators`, `mixer`, `agit` |

### `plan_status`

| Canonical | Accepted source values |
|---|---|
| `OPEN` | `open` |
| `SCHEDULED` | `scheduled` |
| `OVERDUE` | `overdue` |
| `COMPLETED` | `completed`, `complete`, `closed` |
| `CANCELLED` | `cancelled` |

### `frequency`

| Canonical | Accepted source values |
|---|---|
| `DAILY` | `daily`, `d`, `shift` |
| `WEEKLY` | `weekly`, `w` |
| `MONTHLY` | `monthly`, `m` |
| `QUARTERLY` | `quarterly`, `q`, `3 monthly` |
| `SEMI_ANNUAL` | `semi-annual`, `semiannual`, `6 monthly` |
| `ANNUAL` | `annual`, `yearly`, `y`, `12 monthly` |
| `BIENNIAL` | `2 yearly`, `biennial`, `24 monthly` |
