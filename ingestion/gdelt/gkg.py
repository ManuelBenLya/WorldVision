"""GDELT 2.1 Global Knowledge Graph feed: ``YYYYMMDDHHMMSS.gkg.csv.zip``.

One row per news article. It enriches events (which carry no headline or image) by
joining ``Events.SOURCEURL`` = ``GKG.DocumentIdentifier``.

**Column projection at ingestion** (documented exception to ADR-0002): GKG is about
22 MB per decompressed slot and 70% of it is ``GCAM``, which we don't use. We keep 11%
of the volume. The kept columns remain untransformed text.
"""

from __future__ import annotations

import io

import pyarrow as pa
import pyarrow.csv as pacsv

from ingestion.gdelt.core import Feed

GKG_COLUMNS: tuple[str, ...] = (
    "GKGRECORDID",
    "DATE",
    "SourceCollectionIdentifier",
    "SourceCommonName",
    "DocumentIdentifier",
    "Counts",
    "V2Counts",
    "Themes",
    "V2Themes",
    "Locations",
    "V2Locations",
    "Persons",
    "V2Persons",
    "Organizations",
    "V2Organizations",
    "V2Tone",
    "Dates",
    "GCAM",
    "SharingImage",
    "RelatedImages",
    "SocialImageEmbeds",
    "SocialVideoEmbeds",
    "Quotations",
    "AllNames",
    "Amounts",
    "TranslationInfo",
    "Extras",
)
assert len(GKG_COLUMNS) == 27, "GKG 2.1 has 27 columns"

# Columns kept in bronze.
GKG_KEPT_COLUMNS: tuple[str, ...] = (
    "GKGRECORDID",
    "DATE",
    "SourceCollectionIdentifier",
    "SourceCommonName",
    "DocumentIdentifier",
    "Persons",
    "Organizations",
    "V2Tone",
    "SharingImage",
    "TranslationInfo",
    "Extras",  # holds <PAGE_TITLE>, <PAGE_PRECISEPUBTIMESTAMP>, <PAGE_AUTHORS>…
)


def parse_gkg(payload: bytes) -> tuple[pa.Table, int]:
    # GKG occasionally ships invalid UTF-8: replace it instead of aborting.
    clean = payload.decode("utf-8", errors="replace").encode("utf-8")
    invalid_rows = 0

    def on_invalid(_row: pacsv.InvalidRow) -> str:
        nonlocal invalid_rows
        invalid_rows += 1
        return "skip"

    table = pacsv.read_csv(
        io.BytesIO(clean),
        read_options=pacsv.ReadOptions(
            column_names=list(GKG_COLUMNS),
            block_size=64 << 20,  # very long rows (GCAM) must not split blocks
        ),
        parse_options=pacsv.ParseOptions(
            delimiter="\t", quote_char=False, invalid_row_handler=on_invalid
        ),
        convert_options=pacsv.ConvertOptions(
            include_columns=list(GKG_KEPT_COLUMNS),
            column_types={c: pa.string() for c in GKG_KEPT_COLUMNS},
            null_values=[""],
            strings_can_be_null=True,
        ),
    )
    return table, invalid_rows


GKG = Feed(name="gdelt_gkg", suffix=".gkg.csv.zip", parse=parse_gkg)
