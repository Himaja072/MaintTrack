"""End-to-end pipeline orchestration."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd

from .analytics import run_analytics
from .config import PipelineConfig
from .data import generate
from .data.synth import SyntheticDataset
from .ingest import ingest_all
from .reconcile import run_reconciliation
from .reconcile.sql import sql_evidence
from .report.bundle import ReportBundle
from .report.charts import build_charts
from .report.excel import write_excel
from .report.html import write_html
from .report.powerpoint import write_powerpoint
from .report.word import write_word
from .standardize import standardize_all
from .utils import ensure_dir, get_logger, write_json
from .validate import apply_quarantine, evaluate_detection, run_validation

LOGGER = get_logger("pipeline")


@dataclass
class PipelineResult:
    bundle: ReportBundle
    outputs: dict[str, Path] = field(default_factory=dict)
    timings: dict[str, float] = field(default_factory=dict)

    def summary(self) -> str:
        kpis = self.bundle.analytics.kpis
        counts = self.bundle.severity_counts()
        lines = [
            "",
            "  MaintTrack run complete",
            "  " + "─" * 58,
            f"  Assets              {kpis['assets_total']:,} ({kpis['assets_in_service']} in service)",
            f"  Work orders         {kpis['work_orders_total']:,}",
            f"  Findings            {len(self.bundle.findings):,} "
            f"(C {counts['CRITICAL']} / H {counts['HIGH']} / M {counts['MEDIUM']} / L {counts['LOW']})",
            f"  Data quality        {self.bundle.overall_quality():.2f} / 100",
            f"  Detection F1        {self.bundle.detection.f1:.3f} "
            f"(P {self.bundle.detection.precision:.3f} / R {self.bundle.detection.recall:.3f})",
            f"  PM compliance       {kpis['pm_compliance']:.1%}",
            f"  Availability        {kpis['availability']:.2%}",
            f"  Backlog             {kpis['backlog_count']} orders",
            "  " + "─" * 58,
        ]
        for name, path in self.outputs.items():
            lines.append(f"  {name:<18} {path}")
        return "\n".join(lines)


def _load_ground_truth(cfg: PipelineConfig) -> dict[str, Any] | None:
    path = cfg.data_dir / "ground_truth.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _save_artifacts(bundle: ReportBundle, output_dir: Path) -> dict[str, Path]:
    data_dir = ensure_dir(output_dir / "data")
    artifacts: dict[str, Path] = {}

    findings = bundle.findings_frame()
    findings_path = data_dir / "findings.csv"
    findings.to_csv(findings_path, index=False)
    artifacts["findings.csv"] = findings_path

    remediation_path = data_dir / "remediation_log.csv"
    bundle.remediation_frame().to_csv(remediation_path, index=False)
    artifacts["remediation_log.csv"] = remediation_path

    quality_path = data_dir / "data_quality.csv"
    pd.DataFrame([score.to_dict() for score in bundle.validation.scores]).to_csv(quality_path, index=False)
    artifacts["data_quality.csv"] = quality_path

    kpi_path = data_dir / "kpi_snapshot.csv"
    bundle.kpi_table().to_csv(kpi_path, index=False)
    artifacts["kpi_snapshot.csv"] = kpi_path

    sql_path = data_dir / "sql_evidence_index.csv"
    bundle.sql.summary().to_csv(sql_path, index=False)
    artifacts["sql_evidence_index.csv"] = sql_path

    metrics = {
        "generated_at": bundle.generated_at.isoformat(timespec="seconds"),
        "seed": bundle.cfg.seed,
        "window_start": bundle.standardized.window_start.isoformat(),
        "window_end": bundle.standardized.window_end.isoformat(),
        "severity_counts": bundle.severity_counts(),
        "overall_quality": round(bundle.overall_quality(), 4),
        "kpis": {key: (value.isoformat() if hasattr(value, "isoformat") else value) for key, value in bundle.analytics.kpis.items()},
        "detection": bundle.detection.to_dict(),
        "quality": [score.to_dict() for score in bundle.validation.scores],
        "reconciliation": [check.to_dict() for check in bundle.reconciliation.checks],
        "quarantine": bundle.quarantine,
        "ingest": [profile.to_dict() for profile in bundle.ingest.profiles],
        "sql_queries": bundle.sql.summary().to_dict(orient="records"),
    }
    metrics_path = data_dir / "metrics.json"
    write_json(metrics_path, metrics)
    artifacts["metrics.json"] = metrics_path
    return artifacts


def run_pipeline(
    cfg: PipelineConfig,
    *,
    regenerate: bool = True,
    write_reports: bool = True,
    with_charts: bool = True,
    progress: Callable[[str], None] | None = None,
) -> PipelineResult:
    say = progress or (lambda message: LOGGER.info(message))
    timings: dict[str, float] = {}

    def timed(name: str, function):
        start = time.perf_counter()
        say(f"→ {name}")
        value = function()
        timings[name] = round(time.perf_counter() - start, 3)
        return value

    output_dir = ensure_dir(cfg.output_dir)
    dataset: SyntheticDataset | None
    ground_truth: dict[str, Any]
    if regenerate:
        dataset, _written = timed("generate", lambda: generate(cfg))
        ground_truth = dataset.ground_truth
    else:
        dataset = None
        ground_truth = _load_ground_truth(cfg) or {"defects": []}
        if not ground_truth.get("defects"):
            say("! no ground truth found; skipping detection benchmark")

    ingest = timed("ingest", lambda: ingest_all(cfg))
    standardized = timed("standardize", lambda: standardize_all(ingest, cfg))
    validation = timed("validate", lambda: run_validation(standardized, cfg))
    reconciliation = timed("reconcile", lambda: run_reconciliation(standardized, cfg))
    # Quarantine before the SQL pack so the evidence queries run against the same
    # population the KPIs use (analytics queries filter record_status).
    quarantine = apply_quarantine(standardized, validation.findings)
    sql = timed("sql", lambda: sql_evidence(standardized, cfg))
    analytics = timed("analytics", lambda: run_analytics(standardized, cfg))

    detection = evaluate_detection(validation.findings + reconciliation.findings, ground_truth)

    charts = timed("charts", lambda: build_charts(validation, analytics, reconciliation.checks, output_dir / "charts")) if with_charts else {}

    bundle = ReportBundle(
        cfg=cfg,
        dataset=dataset,
        ingest=ingest,
        standardized=standardized,
        validation=validation,
        reconciliation=reconciliation,
        analytics=analytics,
        detection=detection,
        sql=sql,
        quarantine=quarantine,
        output_dir=output_dir,
        charts=charts,
    )

    outputs: dict[str, Path] = {}
    if write_reports:
        outputs["Excel workbook"] = timed("excel", lambda: write_excel(bundle, output_dir / "MaintTrack_Report.xlsx"))
        outputs["Word report"] = timed("word", lambda: write_word(bundle, output_dir / "MaintTrack_Technical_Report.docx"))
        outputs["PowerPoint deck"] = timed("powerpoint", lambda: write_powerpoint(bundle, output_dir / "MaintTrack_Stakeholder_Deck.pptx"))
        outputs["HTML dashboard"] = timed("html", lambda: write_html(bundle, output_dir / "dashboard.html"))

    outputs.update(_save_artifacts(bundle, output_dir))
    manifest = {
        "generated_at": bundle.generated_at.isoformat(timespec="seconds"),
        "seed": cfg.seed,
        "window": {
            "start": bundle.standardized.window_start.isoformat(),
            "end": bundle.standardized.window_end.isoformat(),
            "days": bundle.analytics.kpis["window_days"],
        },
        "counts": {
            "assets": bundle.analytics.kpis["assets_total"],
            "work_orders": bundle.analytics.kpis["work_orders_total"],
            "findings": len(bundle.findings),
            "quarantined_records": sum(bundle.quarantine.values()),
            "sql_queries": len(bundle.sql.meta),
        },
        "timings_seconds": timings,
        "outputs": {name: str(path) for name, path in outputs.items()},
    }
    write_json(output_dir / "run_manifest.json", manifest)
    return PipelineResult(bundle=bundle, outputs=outputs, timings=timings)
