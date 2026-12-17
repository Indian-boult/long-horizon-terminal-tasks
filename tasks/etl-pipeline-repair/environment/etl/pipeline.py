"""Run the whole pipeline: extract -> normalize -> stage -> build -> report."""

from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from . import extract, manifest, report, warehouse
from .config import REJECTS_FILE, REPORT_FILE
from .normalize import Reject, normalize
from .stations import load_stations


@dataclass
class RunSummary:
    files: int = 0
    rows_read: Counter = field(default_factory=Counter)
    staged: Counter = field(default_factory=Counter)
    rejected: Counter = field(default_factory=Counter)
    warnings: list[str] = field(default_factory=list)
    rides: int = 0
    report_rows: int = 0


def run(input_dir: Path, stations_path: Path, db_path: Path, out_dir: Path) -> RunSummary:
    summary = RunSummary()
    stations = load_stations(stations_path)
    specs = manifest.discover(input_dir)
    conn = warehouse.create(db_path)
    try:
        warehouse.load_stations(conn, stations)
        seq = 0
        for spec in specs:
            summary.files += 1
            read = 0
            for raw in extract.read_file(spec):
                read += 1
                summary.rows_read[spec.operator] += 1
                result = normalize(raw, stations)
                if isinstance(result, Reject):
                    summary.rejected[(spec.operator, result.reason)] += 1
                    warehouse.add_reject(conn, result)
                    continue
                seq += 1
                summary.staged[spec.operator] += 1
                warehouse.stage(conn, seq, result)
            if spec.declared_rows is not None and spec.declared_rows != read:
                summary.warnings.append(
                    f"{spec.batch}/{spec.path.name}: manifest says {spec.declared_rows} rows, read {read}"
                )
        summary.rides = warehouse.build_rides(conn)
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        summary.report_rows = report.write_report(conn, out_dir / REPORT_FILE)
        report.write_rejects(conn, out_dir / REJECTS_FILE)
        conn.commit()
    finally:
        conn.close()
    return summary
