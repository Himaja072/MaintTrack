# Repository guide

MaintTrack is a Python package that verifies multi-source maintenance data and generates Office/HTML
documentation. This file is for anyone (human or agent) changing the code.

## Commands

```bash
pip install -e ".[dev]"     # install with dev extras
make demo                   # full pipeline -> outputs/
pytest                      # test suite
pytest --cov=maintrack      # coverage
ruff check src tests        # lint
```

## Layout

- `src/maintrack/` — pipeline stages in execution order: `data` (synthetic sources) → `ingest` →
  `standardize` → `validate` → `reconcile` → `analytics` → `report`.
- `sql/` — named SQL query libraries. Each block starts with `-- name:` and `-- description:` headers;
  `maintrack.reconcile.sql.parse_query_library` reads them.
- `tests/` — one module per stage plus `test_cli.py`, which runs the CLI end to end.
- `outputs/`, `data/raw/`, `data/processed/` — generated artefacts, git-ignored.

## Conventions

- Findings are `Finding` objects with a stable rule ID, severity and suggested fix. Never emit a finding
  without a rule in `validate/rules.py`; add the rule first.
- Values are parsed into `ParsedValue` (`ok` / `missing` / `invalid` / `ambiguous`). Do not let raw
  strings leak into analytics.
- Report modules receive a `ReportBundle` and must not reach into the pipeline or recompute metrics.
- Keep the pipeline deterministic: any randomness goes through the seeded `random.Random` in the
  generator, and finding order must stay stable.
- When a rule, KPI or threshold changes, update `docs/methodology.md` and the README table it appears in.

## Adding a deliverable

1. Add a renderer under `src/maintrack/report/`.
2. Add it to `generate_reports` in `report/__init__.py` so its path lands in the run manifest.
3. Add a structural test in `tests/test_reports.py` (sheets, slides, sections, non-empty output).
