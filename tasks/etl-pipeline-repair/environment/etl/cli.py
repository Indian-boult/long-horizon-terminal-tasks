"""Command line entry point: python -m etl run [options]."""

import argparse
import sys
from pathlib import Path

from . import __version__
from .config import DEFAULT_DB, DEFAULT_INPUT, DEFAULT_OUT, DEFAULT_STATIONS
from .pipeline import run


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m etl", description="Pedalway ride-feed ETL")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)
    run_p = sub.add_parser("run", help="rebuild the warehouse and the report from all batches")
    run_p.add_argument("--input", type=Path, default=DEFAULT_INPUT, help="directory of batch-NNNN folders")
    run_p.add_argument("--stations", type=Path, default=DEFAULT_STATIONS, help="stations.csv")
    run_p.add_argument("--db", type=Path, default=DEFAULT_DB, help="SQLite warehouse file")
    run_p.add_argument("--out", type=Path, default=DEFAULT_OUT, help="output directory")
    run_p.add_argument("--quiet", action="store_true", help="print nothing on success")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "run":
        summary = run(args.input, args.stations, args.db, args.out)
        if not args.quiet:
            print(f"files: {summary.files}")
            for operator in sorted(summary.rows_read):
                rejected = {
                    reason: n for (op, reason), n in sorted(summary.rejected.items()) if op == operator
                }
                print(
                    f"{operator:>11}: read {summary.rows_read[operator]:5d}  "
                    f"staged {summary.staged[operator]:5d}  rejected {rejected or '-'}"
                )
            for warning in summary.warnings:
                print(f"warning: {warning}", file=sys.stderr)
            print(f"rides: {summary.rides}  report rows: {summary.report_rows}")
        return 0
    return 2
