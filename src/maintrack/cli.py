"""Command-line interface for the MaintTrack pipeline."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

import pandas as pd

from . import __version__
from .analytics import RATE_KPIS
from .config import PipelineConfig
from .data import generate
from .ingest import ingest_all
from .pipeline import run_pipeline

COMMANDS = ("all", "report", "generate", "ingest", "validate", "reconcile", "analyze", "score")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="maintrack",
        description="Multi-source maintenance data verification, reconciliation and reporting.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("command", nargs="?", default="all", choices=COMMANDS, help="pipeline stage to run")
    parser.add_argument("--config", type=Path, help="JSON configuration file")
    parser.add_argument("--data-dir", type=Path, help="directory holding the raw source extracts")
    parser.add_argument("--output-dir", type=Path, help="directory for reports and artefacts")
    parser.add_argument("--seed", type=int, help="seed for synthetic data generation")
    parser.add_argument("--skip-data", action="store_true", help="reuse existing raw extracts instead of regenerating them")
    parser.add_argument("--no-reports", action="store_true", help="stop after analytics; do not write Office/HTML deliverables")
    parser.add_argument("--quiet", action="store_true", help="suppress progress logging")
    parser.add_argument("--version", action="version", version=f"maintrack {__version__}")
    return parser


def _configure_logging(quiet: bool) -> None:
    level = logging.WARNING if quiet else logging.INFO
    logging.getLogger("maintrack").setLevel(level)


def _config(args: argparse.Namespace) -> PipelineConfig:
    cfg = PipelineConfig.load(args.config)
    if args.data_dir:
        cfg.data_dir = args.data_dir
    if args.output_dir:
        cfg.output_dir = args.output_dir
    if args.seed is not None:
        cfg.seed = args.seed
    return cfg


def _print_frame(frame: pd.DataFrame, max_rows: int = 20) -> None:
    if frame is None or frame.empty:
        print("  (no rows)")
        return
    with pd.option_context("display.width", 200, "display.max_columns", 30, "display.max_colwidth", 60):
        print(frame.head(max_rows).to_string(index=False))


def _cmd_generate(cfg: PipelineConfig) -> int:
    dataset, _written = generate(cfg)
    rows = [
        ("assets", len(dataset.assets)),
        ("register rows", len(dataset.register)),
        ("CMMS equipment rows", len(dataset.equipment)),
        ("CMMS work orders", len(dataset.work_orders)),
        ("legacy work orders", len(dataset.legacy_wos)),
        ("PM plan rows", len(dataset.pm_plan)),
        ("scope tasks", len(dataset.task_library)),
        ("scope documents", len(dataset.scope_docs)),
        ("injected defects", len(dataset.ground_truth.get("defects", []))),
    ]
    print(f"\nGenerated synthetic sources in {cfg.data_dir}\n" + "─" * 46)
    for label, value in rows:
        print(f"  {label:<24} {value:>8,}")
    return 0


def _cmd_ingest(cfg: PipelineConfig) -> int:
    ingest = ingest_all(cfg)
    profiles = pd.DataFrame([profile.to_dict() for profile in ingest.profiles])
    print(f"\nIngested {len(ingest.profiles)} tables and {len(ingest.scope_documents)} scope documents\n")
    _print_frame(profiles.drop(columns=["columns", "location"]))
    return 0


def _cmd_validate(cfg: PipelineConfig, skip_data: bool) -> int:
    result = run_pipeline(cfg, regenerate=not skip_data, write_reports=False, with_charts=False)
    validation = result.bundle.validation
    print(f"\nValidation: {len(validation.findings)} findings\n")
    _print_frame(pd.DataFrame([score.to_dict() for score in validation.scores]).drop(columns=["findings_by_severity"]))
    print("\nBy severity:", validation.by_severity)
    print("\nTop findings")
    _print_frame(validation.frame().head(15)[["severity", "rule_id", "dataset", "record_key", "field", "message"]])
    return 0


def _cmd_reconcile(cfg: PipelineConfig, skip_data: bool) -> int:
    result = run_pipeline(cfg, regenerate=not skip_data, write_reports=False, with_charts=False)
    reconciliation = result.bundle.reconciliation
    print(f"\nReconciliation: {len(reconciliation.findings)} findings across {len(reconciliation.checks)} checks\n")
    _print_frame(reconciliation.summary_frame().drop(columns=["description"]))
    print("\nDiscrepancies")
    _print_frame(reconciliation.frame().head(20))
    return 0


def _cmd_analyze(cfg: PipelineConfig, skip_data: bool) -> int:
    result = run_pipeline(cfg, regenerate=not skip_data, write_reports=False, with_charts=False)
    analytics = result.bundle.analytics
    print("\nKey performance indicators\n" + "─" * 46)
    for key, value in analytics.kpis.items():
        if isinstance(value, float):
            if key in RATE_KPIS:
                print(f"  {key:<30} {value:.2%}")
            else:
                print(f"  {key:<30} {value:,.2f}")
        else:
            print(f"  {key:<30} {value}")
    print("\nInsights")
    for insight in analytics.insights:
        print(f"  • {insight}")
    print("\nFailure Pareto")
    _print_frame(analytics.failure_pareto)
    print("\nTask coverage", analytics.coverage_summary)
    return 0


def _cmd_score(cfg: PipelineConfig, skip_data: bool) -> int:
    result = run_pipeline(cfg, regenerate=not skip_data, write_reports=False, with_charts=False)
    detection = result.bundle.detection
    print("\nDetection benchmark against injected defects\n" + "─" * 52)
    print(f"  True positives   {detection.true_positives}")
    print(f"  False negatives  {detection.false_negatives}")
    print(f"  False positives  {detection.false_positives}")
    print(f"  Precision        {detection.precision:.3f}")
    print(f"  Recall           {detection.recall:.3f}")
    print(f"  F1               {detection.f1:.3f}")
    if detection.by_defect:
        print()
        _print_frame(pd.DataFrame(
            [{"defect_type": key, **value} for key, value in detection.by_defect.items()]
        ))
    if detection.missed:
        print("\nMissed")
        _print_frame(pd.DataFrame(detection.missed))
    if detection.unexpected:
        print("\nUnexpected findings")
        _print_frame(pd.DataFrame(detection.unexpected))
    return 0


def _cmd_all(cfg: PipelineConfig, skip_data: bool, no_reports: bool) -> int:
    result = run_pipeline(
        cfg,
        regenerate=not skip_data,
        write_reports=not no_reports,
        with_charts=not no_reports,
    )
    print(result.summary())
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    _configure_logging(args.quiet)
    try:
        cfg = _config(args)
        if args.command == "generate":
            return _cmd_generate(cfg)
        if args.command == "ingest":
            return _cmd_ingest(cfg)
        if args.command == "validate":
            return _cmd_validate(cfg, args.skip_data)
        if args.command == "reconcile":
            return _cmd_reconcile(cfg, args.skip_data)
        if args.command == "analyze":
            return _cmd_analyze(cfg, args.skip_data)
        if args.command == "score":
            return _cmd_score(cfg, args.skip_data)
        return _cmd_all(cfg, args.skip_data, args.no_reports)
    except Exception as error:  # pragma: no cover - CLI surface
        print(f"maintrack: error: {error}", file=sys.stderr)
        if logging.getLogger("maintrack").isEnabledFor(logging.DEBUG):
            raise
        return 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
