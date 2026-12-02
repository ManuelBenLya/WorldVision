"""GDELT 2.0 Events feed: ``YYYYMMDDHHMMSS.export.CSV.zip`` (61 TSV columns, no header)."""

from __future__ import annotations

import io

import pyarrow as pa
import pyarrow.csv as pacsv

from ingestion.gdelt.core import Feed
from ingestion.gdelt.schema import EVENT_COLUMNS


def parse_events(payload: bytes) -> tuple[pa.Table, int]:
    """Read every column as text; rows without exactly 61 columns are rejected and
    counted (better to measure it than to break ingestion)."""
    invalid_rows = 0

    def on_invalid(_row: pacsv.InvalidRow) -> str:
        nonlocal invalid_rows
        invalid_rows += 1
        return "skip"

    table = pacsv.read_csv(
        io.BytesIO(payload),
        read_options=pacsv.ReadOptions(column_names=list(EVENT_COLUMNS), encoding="utf8"),
        parse_options=pacsv.ParseOptions(
            delimiter="\t",
            quote_char=False,  # URLs may contain quotes
            invalid_row_handler=on_invalid,
        ),
        convert_options=pacsv.ConvertOptions(
            column_types={c: pa.string() for c in EVENT_COLUMNS},
            null_values=[""],
            strings_can_be_null=True,
        ),
    )
    return table, invalid_rows


EVENTS = Feed(name="gdelt_events", suffix=".export.CSV.zip", parse=parse_events)
