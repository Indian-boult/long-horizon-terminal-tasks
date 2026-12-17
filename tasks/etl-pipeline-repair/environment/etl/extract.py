"""Extract stage: read the operator CSV files listed in the manifests."""

import csv
from dataclasses import dataclass
from typing import Iterator

from .manifest import FileSpec


@dataclass
class RawRow:
    operator: str
    batch: str
    source_file: str
    line: int
    values: dict[str, str]


def read_file(spec: FileSpec) -> Iterator[RawRow]:
    """Yield one RawRow per data line of an operator file.

    Undecodable bytes are replaced instead of aborting the whole batch; rows
    that end up unusable are rejected later and listed in rejects.csv, where
    data ops can follow up with the operator.
    """
    with open(spec.path, encoding="utf-8", errors="replace", newline="") as fh:
        reader = csv.DictReader(fh)
        for values in reader:
            yield RawRow(
                operator=spec.operator,
                batch=spec.batch,
                source_file=spec.path.name,
                line=reader.line_num,
                values=values,
            )
