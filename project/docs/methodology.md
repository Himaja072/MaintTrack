# Methodology

This document describes how MaintTrack verifies maintenance data: what is checked, how, why the
thresholds sit where they do, and what a reader should and should not conclude from the numbers.

It is written to be read alongside the generated reports — every figure in the Word report, workbook or
dashboard can be traced to a section here.

---

## 1. Scope

The method covers the full maintenance data chain for a three-site portfolio:

| Element | Population |
|---|---|
| Assets | 123 records (108 in service) |
| Work orders | 1,331 validated (97 corrective failures, 56 open) |
| Preventive occurrences | 681 PM plan rows against a 33-task controlled library |
| Source extracts | 7 (register, site lookup, CMMS equipment, CMMS work orders, PM plan, legacy history, scope library) |
| Window | 2024-06-18 → 2026-06-27 (739 days) |

Two questions drive everything that follows:

1. **Can each record be trusted** as a description of a real asset or a real maintenance event?
2. **Do the sources agree** with each other about the same asset or event?

## 2. Ingestion and profiling

Each source is read with a reader matched to its format — `openpyxl` for Excel sheets, `sqlite3` for the
CMMS tables, `csv` with delimiter and encoding detection for the legacy export, and a Markdown parser for
the controlled scope documents.

Every source produces an **ingestion profile**: source system, physical location (`file#sheet` or
`file#table`), row count, column count, the raw column names as received, the null ratio and the number of
fully duplicated rows. The profile is what makes the "we received X from Y" statement verifiable, and it
is reported before any cleaning takes place — so the effect of cleaning is measurable.

Header mapping is explicit. Each canonical field has a list of accepted source names
(`asset tag`, `equip_tag`, `TAG`, …); a column that matches nothing is reported as `SCH-002` rather than
silently dropped, and a required column that is absent is `SCH-001` and blocks downstream checks for that
dataset.

## 3. Standardisation

Standardisation converts raw strings into typed, canonical values without losing the evidence of what was
received. Every value is parsed into a `ParsedValue` carrying a status:

| Status | Meaning | Downstream effect |
|---|---|---|
| `ok` | Parsed and in the controlled vocabulary | Usable |
| `missing` | Empty or a recognised missing token | Counts toward completeness |
| `invalid` | Present but unparseable | Raises a format finding; original text retained |
| `ambiguous` | Parseable in more than one way (e.g. `03/04/2025`) | Resolved by declared convention, flagged |

Three details matter in practice:

- **Missing tokens are a vocabulary.** `""`, `-`, `--`, `?`, `N/A`, `TBD`, `unknown`, `none`, `null`,
  `nan`, `#VALUE!` are all treated as missing. Treating only `NaN` as missing is the single most common
  reason a completeness KPI looks better than reality.
- **Dates are parsed against an explicit format list**, not inferred per value — `%Y-%m-%d`, `%d/%m/%Y`,
  `%m/%d/%Y`, `%d-%b-%Y`, `%d.%m.%Y`, ISO timestamps and others — with day-first declared for ambiguous
  values. A date that matches none of them raises `FMT-001` with the original string.
- **Tag normalisation repairs OCR-style confusions** (`O`↔`0`, `I`↔`1`, `S`↔`5`, `B`↔`8`) before
  matching, and records the repair. Duplicates that appear only after normalisation are reported as
  `UNQ-002` — evidence of a real master-data problem, not a parsing artefact.

### Entity resolution

The register and the CMMS equipment master are merged on the normalised asset tag with an outer join:

- The **register wins** for shared engineering attributes (name, class, site, criticality, status); the
  CMMS fills any gaps. The register is the engineering system of record; the CMMS is the operational one.
- `in_register` and `in_cmms` record provenance, and `match_confidence` is 1.0 for a two-source match and
  0.6 for a one-sided record, so downstream readers can weight a record by how well it is corroborated.
- One-sided records are **kept**, not dropped: an asset that exists only in the CMMS is a finding, not a
  row to delete.

## 4. Validation

### Rule design

Each rule has a stable ID, a name, a category, a severity, a quality dimension and a remediation hint. The
design constraints were:

- **One rule, one question.** `CON-001` asks only "is completion before creation?" — never a compound
  check that could be half-true.
- **Evidence, not opinion.** Every finding carries the dataset, record key, field, observed value,
  expected value and a suggested fix. A reviewer can act without re-deriving the logic.
- **No silent correction.** Standardisation repairs formatting; it does not invent values. Anything that
  cannot be repaired becomes a finding.

### Severity model

| Severity | Test | Consequence |
|---|---|---|
| `CRITICAL` | The record is structurally wrong or unusable (duplicate key, orphan reference, impossible chronology) | Record quarantined from KPI calculation; correction required before release |
| `HIGH` | The record is usable but a material attribute is wrong or missing | Correct before the next reporting cycle |
| `MEDIUM` | Quality debt that distorts analysis if it accumulates | Scheduled remediation |
| `LOW` | Cosmetic or informational | Backlog |

Quarantine is applied at record level: a work order with a critical finding is excluded from MTBF, MTTR,
availability, spend and PM compliance, and its value is reported explicitly (`29 records, $1,003,815` in
the reference run) so that the exclusion is visible rather than hidden.

### Quality score

Per dataset, five dimensions are computed in [0, 1]:

| Dimension | Formula |
|---|---|
| Completeness | 1 − (missing required values / required cells) |
| Validity | 1 − (invalid or out-of-domain values / validated cells) |
| Uniqueness | 1 − (duplicate keys / rows) |
| Consistency | 1 − (chronology and status contradictions / rows) |
| Integrity | 1 − (orphan references / rows) |

The dataset score is a severity-weighted penalty:

```
score = 100 × (1 − min(Σ w(f) / (rows × 10), 1))     w = {CRITICAL: 10, HIGH: 5, MEDIUM: 2, LOW: 1}
```

The weights encode blast radius, not frequency: one critical finding costs as much as two high findings
or five medium ones, because a critical finding invalidates the record rather than degrading it.

The portfolio score is the row-weighted mean of dataset scores, so a large, clean dataset is not
penalised by a small, messy one — and vice versa.

## 5. Detection benchmark

A validation suite that reports "no issues" is indistinguishable from one that does nothing. To make the
suite measurable, the generator injects defects with known labels (dataset, record key, defect type,
field) before the pipeline runs, and the engine's output is scored against them:

- **True positive** — a finding shares the defect's dataset, record key, defect family and field.
- **False negative** — a labelled defect with no matching finding.
- **False positive** — a finding in a scored defect family that matches no labelled defect.

The legacy export is excluded from scoring because it is a derived copy of the CMMS; findings there mirror
the primary source rather than representing independent defects.

The reference run scores 86/86 (precision 1.00, recall 1.00, F1 1.00) across 21 defect types. This is a
*coverage* measure of the rule set against the failure modes it was designed for — not a claim that the
rule set catches every possible defect in an arbitrary dataset.

## 6. Reconciliation

Validation asks whether a record is internally sound. Reconciliation asks whether independent sources
agree about the same object.

| Check | Population | Matching | Basis |
|---|---|---|---|
| `REC-AST` | register (120 unique tags) vs CMMS equipment (118) | normalised tag | matched / largest source |
| `REC-WO` | legacy history (516) vs CMMS work orders (1,350) | normalised WO number | matched / legacy records |
| `REC-PM` | PM plan task references vs scope task library | task ID and asset type | planned tasks with a controlled definition |

The basis is stated for each check because a match rate is meaningless without it: 99.0% of legacy records
being present in the CMMS measures **migration completeness**, while 95.8% of the register being present
in the CMMS measures **master-data alignment**. Quoting either without its denominator would be
misleading.

Matching emits three classes of finding:

- **One-sided** — the object exists in one source only (`REC-001`, `REC-002`, `REC-004`).
- **Conflicting** — the object exists in both but a shared attribute differs (`REC-003`, `REC-005`).
- **Drifted** — the preventive definition disagrees with the controlled document (`REC-006`, `REC-007`,
  `REC-008`).

### SQL evidence pack

Every reconciliation and analytics statement is also expressed as a named SQL query in `sql/`. The
standardised frames are loaded into an in-memory SQLite database, the queries execute against it, and the
result of each — rows returned, status, error — is recorded in `outputs/data/sql_evidence_index.csv` and
reproduced in the workbook's `SQL Evidence` sheet.

This exists for one reason: a reviewer should be able to check a number without reading Python. The query
library is plain text, version-controlled, and uses the same canonical column names as the data
dictionary.

## 7. Analytics definitions

| KPI | Formula | Notes |
|---|---|---|
| MTBF | (in-service asset-hours − total downtime) / failure count | asset-hours = in-service assets × window hours |
| MTTR | failure downtime / failure count | failure = completed `CM`/`EM` work order |
| Availability | MTBF / (MTBF + MTTR) | converges to uptime share as failures accumulate |
| PM compliance | PM occurrences completed on or before due date / occurrences due | 90% target |
| Schedule compliance | completed work orders with `completed ≤ scheduled` / completed | |
| Repeat failure rate | failures repeating on the same asset and failure code within 30 days / failures | window configurable |
| Backlog | open work orders, aged from creation | labour hours carried as exposure |

Supporting analyses: failure-mode Pareto (count and downtime share), bad-actor ranking by cost and
downtime, backlog ageing buckets (0–30/31–60/61–90/90+), PM compliance by month and crew, and the
task-selection matrix that maps each failure mode to the preventive tasks that claim to mitigate it.

## 8. Documentation design

Each deliverable answers a different question for a different reader:

| Artefact | Reader | Question it answers |
|---|---|---|
| HTML dashboard | Anyone, first contact | What is the state of the data and what should we fix? |
| Excel workbook | Data owners and analysts | Which record, which field, which rule — and what do I do about it? |
| Word report | Engineering and quality management | How was this verified, what did we find, what do we recommend? |
| PowerPoint deck | Stakeholders in a validation meeting | What are the five things I need to decide today? |

All four are generated from the same `ReportBundle`, so a number cannot differ between them.

## 9. Assumptions

- The register is the engineering system of record for asset attributes; the CMMS is authoritative for
  maintenance events.
- The legacy export is a subset of the CMMS population after migration; records missing from the CMMS are
  migration gaps, not legitimate retirements.
- Scope documents in `scope_docs/` are the controlled definition of preventive work; the PM plan is
  expected to conform to them, not the reverse.
- Costs are in a single currency and are not inflation-adjusted across the window.
- Downtime is recorded in hours and is attributed to the asset, not to a production line.

## 10. Reproducing the results

```bash
maintrack all --seed 42
```

Generation, standardisation and finding order are deterministic; the same seed reproduces the same
records, the same 120 findings and the same KPIs. Changing the seed produces a different portfolio with
the same statistical structure, which is useful for testing that the rule set is not tuned to one dataset.

## 11. What this method does not do

- It does not infer missing values. A blank failure code stays a finding.
- It does not reconcile against financial ledger data or spare-parts inventory.
- It does not model production loss, only equipment downtime.
- It does not claim the severity weights are universal; they encode a defensible default and are
  configurable per engagement.
