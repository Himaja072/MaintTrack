# MaintTrack

**Multi-source maintenance data verification, cross-source reconciliation and technical documentation.**

MaintTrack takes the messy reality of maintenance data — an engineering asset register in Excel, a CMMS
database export, a legacy work-order history, a preventive-maintenance plan and a controlled scope
library — and turns it into a verified, traceable, auditable data product with the documentation pack a
reliability team actually hands to stakeholders.

It is a complete, runnable pipeline: synthetic multi-source data generation → ingestion → standardisation
→ rule-based validation → cross-source reconciliation → SQL evidence pack → reliability analytics →
Excel / Word / PowerPoint / HTML deliverables.

```
123 assets · 1,331 work orders · 7 source extracts · 30 validation rules · 19 named SQL queries
120 findings (26 critical / 68 high / 24 medium / 2 low) · data quality 98.15 / 100 · detection F1 1.00
17-sheet workbook · 9-chapter technical report · 11-slide deck · single-file HTML dashboard
```

![MaintTrack dashboard](docs/screenshots/dashboard.png)

---

## Contents

- [Why this exists](#why-this-exists)
- [What it does](#what-it-does)
- [Results at a glance](#results-at-a-glance)
- [Quick start](#quick-start)
- [Command line](#command-line)
- [Deliverables](#deliverables)
- [Architecture](#architecture)
- [Data sources](#data-sources)
- [Validation engine](#validation-engine)
- [Reconciliation and the SQL evidence pack](#reconciliation-and-the-sql-evidence-pack)
- [Reliability analytics](#reliability-analytics)
- [Design decisions](#design-decisions)
- [Testing and quality gates](#testing-and-quality-gates)
- [Project layout](#project-layout)
- [Using your own data](#using-your-own-data)
- [Limitations](#limitations)

---

## Why this exists

Maintenance and reliability teams rarely suffer from a lack of data. They suffer from data that cannot be
trusted: assets that exist in the register but not in the CMMS, work orders that were never migrated from
the legacy system, completion dates before creation dates, cost outliers that distort every spend KPI,
preventive tasks that reference procedures nobody can find, and scope documents whose revision no longer
matches what the planners execute.

The consequence is not cosmetic. Bad records silently corrupt MTBF, availability, PM compliance and
backlog reporting — the exact numbers used to justify capital spend and maintenance strategy. And when
someone asks "where did this number come from?", there is usually no answer.

MaintTrack exists to make that answerable:

1. **Every record is traceable** to its source extract (`file#sheet` or `file#table`) and its record key.
2. **Every defect is traceable** to a rule with a documented definition, severity and remediation.
3. **Every headline KPI is traceable** to a named SQL query that anyone can re-run.

## What it does

| Stage | Module | Output |
|---|---|---|
| 1. Generate | `maintrack.data.synth` | 7 realistic source extracts with 86 injected, labelled defects |
| 2. Ingest | `maintrack.ingest` | Typed frames + an ingestion profile per source (rows, columns, null ratio) |
| 3. Standardise | `maintrack.standardize` | Canonical asset master, validated work orders, PM plan, task library |
| 4. Validate | `maintrack.validate` | 30-rule engine → findings register with severity and suggested fix |
| 5. Reconcile | `maintrack.reconcile` | Register↔CMMS, legacy↔CMMS and PM plan↔scope reconciliation summaries |
| 6. Evidence | `maintrack.reconcile.sql` | 19 named SQL queries executed against the standardised data in SQLite |
| 7. Analyse | `maintrack.analytics` | Reliability KPIs, failure Pareto, bad actors, backlog ageing, task-selection matrix |
| 8. Report | `maintrack.report` | Excel workbook, Word report, PowerPoint deck, HTML dashboard, CSV extracts |

Everything is deterministic: the same seed and source files produce byte-identical findings, CSVs, chart
PNGs, dashboard HTML and workbook contents. The only fields that vary between two runs are the generation
timestamp (`metrics.json`, the workbook's `docProps/core.xml`) and the wall-clock timings in
`run_manifest.json`, so any number in a report can be reproduced on demand.

## Results at a glance

Produced by `maintrack all` with the default seed (42) over a two-year window (2024-06-18 → 2026-06-27):

| Metric | Value | Note |
|---|---|---|
| Assets reconciled | 123 | 108 in service across 3 sites |
| Work orders analysed | 1,331 | 97 corrective failures, 56 open |
| Findings raised | 120 | 26 critical, 68 high, 24 medium, 2 low |
| Overall data quality | **98.15 / 100** | row-weighted across 6 datasets |
| Detection benchmark | **F1 = 1.00** | 86 of 86 injected defects recovered, 0 false positives |
| PM compliance | 71.5% | against a 90% target; 91 PM occurrences missed |
| Fleet availability | 99.98% | MTBF 19,743 h, MTTR 3.8 h |
| Maintenance spend | $352,612 | 29 records quarantined ($1,003,815 excluded from KPIs) |
| Reconciliation match | 95.8% / 99.0% / 82.5% | register↔CMMS, legacy↔CMMS, plan↔scope |

## Quick start

Requires Python 3.11+.

```bash
git clone <repo-url> maintrack && cd maintrack
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
maintrack all
```

The run takes a few seconds and writes everything to `outputs/`:

```
outputs/
├── MaintTrack_Report.xlsx              17-sheet workbook
├── MaintTrack_Technical_Report.docx    9 chapters, 25 tables, 8 figures
├── MaintTrack_Stakeholder_Deck.pptx    11 slides
├── dashboard.html                      self-contained dashboard (images embedded)
├── charts/                             10 PNG figures
├── data/                               findings, remediation log, KPIs, SQL evidence index, metrics
└── run_manifest.json                   stage timings, output paths, summary counts
```

Open `outputs/dashboard.html` in any browser — it has no external dependencies.

## Command line

```
maintrack [stage] [--config FILE] [--data-dir DIR] [--output-dir DIR]
                   [--seed N] [--skip-data] [--no-reports] [--quiet]
```

| Stage | What it runs |
|---|---|
| `generate` | Synthesise the seven raw source extracts into `data/raw/` |
| `ingest` | Read every source, infer types, profile nulls and duplicates |
| `validate` | Standardise and run the 30-rule validation engine |
| `reconcile` | Cross-source reconciliation plus the SQL evidence pack |
| `analyze` | Reliability, bottleneck and task-selection analytics |
| `score` | Benchmark detection against the injected defect labels |
| `report` | Write the Excel, Word, PowerPoint and HTML deliverables |
| `all` | The full pipeline (default) |

Useful flags:

```bash
maintrack all --seed 7                  # a different synthetic portfolio
maintrack all --skip-data               # re-run analytics/reporting on existing extracts
maintrack analyze                       # stop before the Office deliverables
maintrack all --config config/pipeline.example.json
```

## Deliverables

### Excel workbook — `MaintTrack_Report.xlsx`

Seventeen sheets, all with frozen headers, filters, banded rows and conditional severity colours:

`Cover` · `Executive Summary` · `Data Quality` · `Findings Register` · `Reconciliation` · `Asset Master` ·
`Work Orders (Validated)` · `Work Orders (Quarantined)` · `Reliability KPIs` · `Failure Pareto` ·
`Backlog Ageing` · `PM Compliance` · `Task Selection` · `Remediation Log` · `SQL Evidence` ·
`Charts` · `Data Dictionary`

### Word report — `MaintTrack_Technical_Report.docx`

A client-ready technical report with a cover page, contents and nine chapters: executive summary; scope,
sources and method; data quality assessment; cross-source reconciliation; reliability performance;
maintenance bottlenecks; task selection and scope validation; recommendations and remediation plan; and
conclusion — followed by three appendices (rule catalogue, SQL query index, data dictionary). Every table repeats its header row
across pages and carries the evidence it was derived from.

### PowerPoint deck — `MaintTrack_Stakeholder_Deck.pptx`

Eleven 16:9 slides built for a validation meeting: title, executive summary, approach, data quality,
critical and high findings, cross-source reconciliation, reliability, bottlenecks, task selection and
scope coverage, recommendations, and next steps.

### HTML dashboard — `dashboard.html`

A single self-contained file (no CDN, no JavaScript framework, images embedded as base64) with a sticky
navigation bar, KPI tiles, chart panels and fully rendered data tables — suitable for emailing or hosting
on an intranet.

### Machine-readable outputs

`outputs/data/` holds `findings.csv`, `remediation_log.csv`, `data_quality.csv`, `kpi_snapshot.csv`,
`sql_evidence_index.csv` and `metrics.json`, so downstream tools can consume the same verified numbers.

## Architecture

```
data/raw/                          (generated or supplied extracts)
├── asset_register.xlsx            Register + Sites sheets
├── cmms.sqlite                    equipment · work_orders · pm_plan
├── legacy_wo_history.csv          pre-migration history
└── scope_docs/*.docx              controlled O&M scope documents
        │
        ▼
  ingest ──► standardize ──► validate ──► reconcile ──► analytics ──► report
  (typed     (canonical      (30 rules,   (3 cross-source  (KPIs,      (Excel, Word,
   frames,    schema,         severity,    checks + 19      Pareto,     PPTX, HTML,
   profiles)  entity         suggested    SQL queries)     backlog,    CSV, JSON)
              resolution)    fixes)                        coverage)
```

| Package | Responsibility |
|---|---|
| `maintrack/config.py` | Typed pipeline configuration, JSON loading, directory resolution |
| `maintrack/data/` | Synthetic portfolio generator with labelled defect injection |
| `maintrack/ingest/` | Excel/SQLite/CSV/Markdown readers, schema mapping, profiling |
| `maintrack/standardize/` | Value parsing, enum normalisation, OCR repair, entity resolution |
| `maintrack/validate/` | Rule catalogue, rule engine, severity model, detection scoring |
| `maintrack/reconcile/` | Cross-source matching, conflict detection, SQL query library |
| `maintrack/analytics/` | Reliability, bottleneck and task-selection analytics |
| `maintrack/report/` | Chart generation and the four document renderers |
| `maintrack/pipeline.py` | Orchestration, stage timings, run manifest |

## Data sources

The generator deliberately mimics the formats a real project would receive — including the traps.

| Source | Format | Rows | Why it is here |
|---|---|---|---|
| `asset_register` | Excel, 2 sheets | 123 | Engineering-controlled register; `Sites` sheet provides the site lookup |
| `cmms_equipment` | SQLite table | 118 | CMMS equipment master, abbreviated column names, coded values |
| `cmms_work_orders` | SQLite table | 1,352 | Primary work-order history (17 columns, mixed date formats) |
| `pm_plan` | SQLite table | 681 | Preventive schedule with task references and scope revisions |
| `legacy_work_orders` | CSV, legacy headers | 517 | Pre-migration history with `WO_NUM`/`TAG` style headers |
| `scope_task_library` | Markdown documents | 33 | Controlled task definitions parsed out of scope documents |
| `site_lookup` | Excel sheet | 3 | Reference data used to resolve site codes |

The generator injects 86 defects across 21 defect types — missing values, unparseable dates, duplicate
keys, orphan asset references, negative costs, future dates, completion before creation, invalid
enumerations, scope revision drift and more — and records each one with its dataset, record key and
field. That label set is what makes the detection benchmark meaningful rather than decorative.

## Validation engine

Thirty rules across eleven categories, each with a stable ID, a severity, a quality dimension and a
remediation hint:

| Category | Rules | Examples |
|---|---|---|
| Schema | SCH-001, SCH-002 | required column missing, unmapped source column |
| Completeness | CMP-001, CMP-002 | required value missing, failure code missing on corrective work |
| Format | FMT-001 … FMT-003 | unparseable date, invalid asset tag, non-numeric in numeric field |
| Domain | DOM-001 | value outside controlled vocabulary |
| Range | RNG-001 … RNG-004 | negative value, operational maximum, implausible install date, future date |
| Uniqueness | UNQ-001, UNQ-002 | duplicate primary key, duplicate asset after tag normalisation |
| Integrity | REF-001, REF-002 | orphan asset reference, unknown preventive task reference |
| Consistency | CON-001 … CON-003 | completion before creation/start, status disagrees with completion date |
| Timeliness | TML-001 | stale asset record |
| Outlier | OUT-001, OUT-002 | cost and downtime outliers (robust statistics) |
| Reconciliation | REC-001 … REC-008 | missing from CMMS/register, attribute conflicts, PM frequency drift, scope gaps |

Severity drives the workflow, not just the colour: `CRITICAL` findings quarantine the record from KPI
calculation, `HIGH` findings require correction before the next reporting cycle, `MEDIUM` and `LOW`
findings are queued as data-quality debt.

Two scoring layers run over the result:

- **Quality score** — per dataset, combining completeness, validity, uniqueness, integrity and
  consistency into a 0–100 score with a letter grade (A–D), row-weighted into one overall figure.
- **Detection benchmark** — precision, recall and F1 against the injected defect labels, broken down by
  defect type, with the missed and unexpected defects listed explicitly.

## Reconciliation and the SQL evidence pack

Three cross-source checks compare what should be the same population:

| Check | Left | Right | Basis |
|---|---|---|---|
| `REC-AST` | asset register | CMMS equipment | matched / largest source |
| `REC-WO` | legacy work orders | CMMS work orders | matched / legacy records (migration completeness) |
| `REC-PM` | PM plan | controlled scope documents | planned tasks with a controlled task definition |

Each check reports counts, matched records, one-sided records, attribute conflicts and a match rate, and
emits findings for every mismatch it can attribute to a record.

The **SQL evidence pack** holds 19 named queries in two libraries — `sql/reconciliation_queries.sql`
(11 cross-source checks) and `sql/analytics_queries.sql` (8 analytics queries: failure Pareto, repeat
failures, backlog ageing, PM compliance by crew, MTBF by asset, technician workload, monthly throughput,
cost by asset type). Every block is declared with `-- name:` and `-- description:` headers, executed
against the standardised data loaded into an in-memory SQLite database, and reported with row counts and
status. The libraries are plain text files, so a reviewer can read the exact SQL behind any number without
reading Python. The analytics queries filter on `record_status`, so they run against exactly the same
validated population as the KPIs — the SQL totals and the headline figures agree to the cent. When the
package is installed, the libraries are resolved from the install scheme's `share/maintrack/sql`
directory; set `MAINTRACK_SQL_DIR` to point at a different copy:

```sql
-- name: asset_missing_in_cmms
-- description: Assets present in the engineering register but absent from the CMMS
SELECT r.asset_id, r.asset_name, r.site, r.status
FROM asset_register r
LEFT JOIN cmms_equipment c ON c.asset_id = r.asset_id
WHERE c.asset_id IS NULL
ORDER BY r.asset_id;
```

`outputs/data/sql_evidence_index.csv` records each query, its description, source file, rows returned and
execution status.

## Reliability analytics

| KPI | Definition |
|---|---|
| Availability | MTBF / (MTBF + MTTR) |
| MTBF | (in-service asset-hours − downtime) / failure count |
| MTTR | failure downtime / failure count |
| PM compliance | PM occurrences completed on time / PM occurrences due |
| Schedule compliance | work orders completed by their scheduled date |
| Repeat failure rate | failures repeating on the same asset and failure code within 30 days |
| Backlog | open work orders with age and labour-hour exposure |

On top of the KPIs: a failure-mode Pareto, bad-actor ranking by cost and downtime, backlog ageing buckets,
a PM compliance trend, and a **task-selection matrix** that crosses failure modes against preventive tasks
to expose modes with no mitigating task in the controlled scope.

## Design decisions

**Parsing is explicit, not implicit.** Every value goes through a `ParsedValue` that records whether it
was `ok`, `missing`, `invalid` or `ambiguous`. Nothing silently becomes `NaN`; a date that could not be
parsed raises `FMT-001` with the original text preserved, so the finding is actionable.

**Missing values are a vocabulary, not a null.** `""`, `-`, `N/A`, `TBD`, `unknown`, `#VALUE!` and friends
are all recognised as missing, because that is what real extracts contain.

**Entity resolution is separate from validation.** Tag normalisation (case, whitespace, OCR-style
confusions such as `O`/`0` and `I`/`1`) runs before matching, and the resulting duplicates are themselves
reported as `UNQ-002` rather than being silently collapsed.

**Quarantine, then calculate.** Records failing critical integrity checks are excluded from KPI
calculation and reported separately, so an implausible cost cannot distort the spend figures that
management sees. The value of quarantined records is reported explicitly ($1,003,815 in the reference run).

**Determinism is a feature.** Seeded generation plus a stable ordering of findings means the same command
always produces the same report — a prerequisite for review, diffing and regression testing.

**Reporting is a pure function of the analysis.** The document builders receive a `ReportBundle` and know
nothing about the pipeline. Adding a new deliverable means adding one renderer, not touching analytics.

## Testing and quality gates

```bash
pytest                       # 88 tests, ~92% statement coverage
pytest --cov=maintrack       # coverage report
ruff check src tests         # lint (clean)
```

CI runs lint, the test suite and a full end-to-end pipeline on Python 3.11, 3.12 and 3.13, then asserts
that every deliverable exists and is non-empty (`.github/workflows/ci.yml`).

The suite covers value parsing and enum repair, standardisation and entity resolution, every rule
category, the reconciliation checks, the SQL query library (all 19 queries execute and return a status),
analytics invariants, document structure (sheet names, slide counts, section presence) and the CLI
end-to-end.

## Project layout

```
maintrack/
├── src/maintrack/
│   ├── cli.py              argument parsing and stage dispatch
│   ├── pipeline.py         orchestration, timings, manifest
│   ├── config.py           typed configuration
│   ├── models.py           Finding, Severity, Category, ReconciliationSummary
│   ├── utils.py            logging, JSON-safe conversion, IO helpers
│   ├── data/               synthetic generator + defect injector
│   ├── ingest/             readers, schema maps, profiling
│   ├── standardize/        value parsing, enums, entity resolution
│   ├── validate/           rules, engine, scoring
│   ├── reconcile/          matching, conflicts, SQL library runner
│   ├── analytics/          reliability, bottlenecks, task selection
│   └── report/             theme, charts, excel, word, powerpoint, html
├── sql/                    named SQL query libraries (reconciliation, analytics)
├── config/                 example pipeline configuration
├── tests/                  pytest suite
├── docs/                   methodology, data dictionary, screenshots
└── outputs/                generated deliverables (git-ignored)
```

## Using your own data

The pipeline reads from `data/raw/` by default; point `--data-dir` at a directory with the same file
names and the same logical columns (column names are mapped in `src/maintrack/ingest/sources.py`), and
skip generation:

```bash
maintrack all --skip-data --data-dir /path/to/extracts
```

The mapping layer is where a real engagement starts: register the source column names, the controlled
vocabularies used by that CMMS, and the site lookup, and the validation, reconciliation and reporting
stages run unchanged.

## Limitations

- The dataset is synthetic. It is designed to be realistic in structure and failure modes, not to
  reproduce any specific plant.
- Validation rules encode general maintenance-data expectations; thresholds (cost outliers, staleness,
  operational maxima) are configurable but ship with sensible defaults.
- The SQL evidence pack runs on SQLite. The queries are portable ANSI SQL apart from date functions, which
  are isolated per query.
- Office documents are generated with `openpyxl`, `python-docx` and `python-pptx`; no Microsoft Office
  installation is required.

## License

MIT — see [LICENSE](LICENSE).
