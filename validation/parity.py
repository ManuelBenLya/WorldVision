"""Check that dbt builds the same tables on DuckDB and on Athena: ``make parity``.

The models are written once for both engines (ADR-0006), and some SQL behaves differently
without failing: integer division, NULLs in greatest(), regular expressions. This builds
the project on both engines from the test fixtures and compares every model and seed row
by row:

1. ingest the fixtures into a temporary local lake;
2. build on DuckDB;
3. upload the same files to s3://<lake>/parity/bronze/ and point copies of the Glue bronze
   tables at them, in the parity_bronze database;
4. build on Athena into parity_* databases (WORLDVISION_SCHEMA_PREFIX), never touching the
   real tables;
5. run both once more, through the incremental path, and compare.

Needs AWS credentials, the lake bucket in WORLDVISION_LAKE_URI and the workgroup in
WORLDVISION_ATHENA_WORKGROUP (the Makefile sets them). A run costs well under a cent.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
from pyarrow import fs as pafs

from serving.athena import unload_select_list

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "fixtures"
DBT = Path(sys.executable).parent / "dbt"
PREFIX = "parity_"

REL_TOL = 1e-9  # floating-point sums depend on the order rows are added in
ABS_TOL = 1e-12
TIMESTAMP_TOL_US = 1_000  # Athena reads bronze timestamps with millisecond precision

TABLE_INPUT_KEYS = (
    "Name",
    "Description",
    "Owner",
    "Retention",
    "StorageDescriptor",
    "PartitionKeys",
    "TableType",
    "Parameters",
)


# --- Comparison ------------------------------------------------------------------------


@dataclass
class Comparison:
    name: str
    rows: int = 0
    problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems


def _kind(dtype: pa.DataType) -> str:
    if pa.types.is_floating(dtype) or pa.types.is_decimal(dtype):
        return "float"
    if pa.types.is_integer(dtype):
        return "int"
    if pa.types.is_timestamp(dtype):
        return "timestamp"
    if pa.types.is_date(dtype):
        return "date"
    if pa.types.is_boolean(dtype):
        return "bool"
    if pa.types.is_string(dtype) or pa.types.is_large_string(dtype):
        return "string"
    if pa.types.is_null(dtype):
        return "null"
    if pa.types.is_list(dtype) or pa.types.is_large_list(dtype):
        # The item's name differs (DuckDB writes "l", Athena "element"): only its type counts.
        return f"list<{_kind(dtype.value_type)}>"
    return str(dtype)


LIST_ITEMS = {"float": pa.float64(), "int": pa.int64(), "string": pa.string()}


def _normalize(column: pa.ChunkedArray, kind: str) -> pa.ChunkedArray:
    """Comparable values: float64, int64, UTC epoch microseconds, date32, string."""
    if kind == "float":
        return column.cast(pa.float64())
    if kind == "int":
        return column.cast(pa.int64())
    if kind == "timestamp":
        # The epoch value is UTC whether or not the type carries a time zone.
        return column.cast(pa.timestamp("us", tz=column.type.tz)).cast(pa.int64())
    if kind == "date":
        return column.cast(pa.date32())
    if kind == "string":
        return column.cast(pa.string())
    if kind.startswith("list<") and kind[5:-1] in LIST_ITEMS:
        return column.cast(pa.list_(LIST_ITEMS[kind[5:-1]]))
    return column


def _same_list(a: list | None, b: list | None, item: str) -> bool:
    if a is None or b is None:
        return a is None and b is None
    if len(a) != len(b):
        return False
    if item == "float":
        x = np.array([np.nan if v is None else v for v in a], dtype=float)
        y = np.array([np.nan if v is None else v for v in b], dtype=float)
        return bool(np.isclose(x, y, rtol=REL_TOL, atol=ABS_TOL, equal_nan=True).all())
    return a == b


def _same(left: pa.ChunkedArray, right: pa.ChunkedArray, kind: str) -> np.ndarray:
    """Element-wise equality, with NULL equal to NULL and tolerances for floats and times."""
    if kind.startswith("list<"):
        pairs = zip(left.to_pylist(), right.to_pylist(), strict=True)
        return np.array([_same_list(a, b, kind[5:-1]) for a, b in pairs], dtype=bool)
    if kind == "float":
        a = left.to_numpy(zero_copy_only=False).astype(float)
        b = right.to_numpy(zero_copy_only=False).astype(float)
        return np.isclose(a, b, rtol=REL_TOL, atol=ABS_TOL, equal_nan=True)
    both_null = pc.and_(pc.is_null(left), pc.is_null(right))
    if kind == "timestamp":
        equal = pc.less_equal(pc.abs(pc.subtract(left, right)), TIMESTAMP_TOL_US)
    else:
        equal = pc.equal(left, right)
    # Kleene OR: NULL (unknown equality) or TRUE (both NULL) is TRUE.
    return pc.fill_null(pc.or_kleene(equal, both_null), False).to_numpy(zero_copy_only=False)


def compare_tables(name: str, left: pa.Table, right: pa.Table) -> Comparison:
    """Compare two versions of a table regardless of row order and column name case."""
    result = Comparison(name, rows=left.num_rows)
    left = left.rename_columns([c.lower() for c in left.column_names])
    right = right.rename_columns([c.lower() for c in right.column_names])

    # UNLOAD writes no file for an empty result, so an empty Athena table has no columns.
    if left.num_rows == 0 and right.num_rows == 0 and not right.column_names:
        return result
    if set(left.column_names) != set(right.column_names):
        only_left = sorted(set(left.column_names) - set(right.column_names))
        only_right = sorted(set(right.column_names) - set(left.column_names))
        result.problems.append(f"columns only in DuckDB {only_left}, only in Athena {only_right}")
        return result
    if left.num_rows != right.num_rows:
        result.problems.append(f"{left.num_rows} rows in DuckDB, {right.num_rows} in Athena")
        return result

    columns, left_values, right_values, kinds = left.column_names, {}, {}, {}
    for column in columns:
        left_kind, right_kind = _kind(left[column].type), _kind(right[column].type)
        if left_kind == right_kind or "null" in (left_kind, right_kind):
            kind = right_kind if left_kind == "null" else left_kind  # all-NULL: no type
        else:
            result.problems.append(
                f"{column}: type {left[column].type} in DuckDB, {right[column].type} in Athena"
            )
            if not {left_kind, right_kind} <= {"int", "float"}:
                continue
            kind = "float"
        kinds[column] = kind
        left_values[column] = _normalize(left[column], kind)
        right_values[column] = _normalize(right[column], kind)

    # Same order on both sides: sort by every exact column first, floats last. Lists cannot
    # be sort keys: they are compared once the rows are in order.
    order = sorted(kinds, key=lambda c: (kinds[c] == "float", columns.index(c)))
    sort_keys = [(c, "ascending", "at_end") for c in order if not kinds[c].startswith("list<")]
    left_sorted = pa.table(left_values).sort_by(sort_keys)
    right_sorted = pa.table(right_values).sort_by(sort_keys)

    for column in order:
        same = _same(left_sorted[column], right_sorted[column], kinds[column])
        if not same.all():
            row = int(np.argmin(same))
            result.problems.append(
                f"{column}: {int((~same).sum())} of {len(same)} rows differ, e.g. "
                f"DuckDB {left_sorted[column][row].as_py()!r} vs "
                f"Athena {right_sorted[column][row].as_py()!r}"
            )
    return result


# --- Builds ----------------------------------------------------------------------------


def ingest_fixtures(data_dir: Path) -> Path:
    """The test fixtures as a local bronze lake, the one `make fixture-lake` builds."""
    from enrichment import headlines, story_groups
    from ingestion import geonames, ucdp, worldbank
    from ingestion.gdelt import core
    from ingestion.gdelt.events import EVENTS
    from ingestion.gdelt.gkg import GKG
    from ingestion.settings import Settings

    # lake_uri=None explicitly: WORLDVISION_LAKE_URI points at the real lake bucket.
    settings = Settings(data_dir=data_dir, lake_uri=None)
    assert settings.lake.is_local
    core.ingest_file(EVENTS, FIXTURES / "20261201210000.export.CSV", settings)
    core.ingest_file(GKG, FIXTURES / "20261201210000.gkg.csv", settings)
    worldbank.load_file(FIXTURES / "worldbank_indicators.json", settings)
    ucdp.load_file(FIXTURES / "GEDEvent_v26_0_10.csv", settings)
    geonames.load_file(FIXTURES / "cities1000.txt", settings)
    headlines.load_file(FIXTURES / "headline_labels.csv", settings.lake)
    story_groups.load_file(FIXTURES / "story_groups.csv", settings.lake)
    return settings.lake_dir / "bronze"


def copy_project(work_dir: Path) -> Path:
    """A copy of the dbt project, so the repo's transform/target stays untouched."""
    project = work_dir / "transform"
    shutil.copytree(
        ROOT / "transform", project, ignore=shutil.ignore_patterns("target", "logs", ".user.yml")
    )
    return project


def run_dbt(project: Path, env: dict[str, str], *args: str) -> None:
    command = [str(DBT), "--no-use-colors", *args]
    command += ["--project-dir", str(project), "--profiles-dir", str(project)]
    result = subprocess.run(command, env=env, capture_output=True, text=True)
    if result.returncode != 0:
        sys.exit(f"`dbt {' '.join(args)}` failed:\n{result.stdout[-6000:]}")


def model_relations(project: Path, target_path: str) -> dict[str, tuple[str, str]]:
    """name → (schema, table) of every model and seed, from the manifest of a build."""
    manifest = json.loads((project / target_path / "manifest.json").read_text())
    return {
        node["name"]: (node["schema"], node["alias"])
        for node in manifest["nodes"].values()
        if node["resource_type"] in ("model", "seed")
    }


def kept_relations(project: Path, target_path: str) -> list[tuple[str, str]]:
    """(schema, table) of the models with ``full_refresh: false``, which keep their rows
    through ``--full-refresh`` (the dashboard's history, ADR-0004 amendment)."""
    manifest = json.loads((project / target_path / "manifest.json").read_text())
    return [
        (node["schema"], node["alias"])
        for node in manifest["nodes"].values()
        if node["resource_type"] == "model" and node["config"].get("full_refresh") is False
    ]


def upload_bronze(local_bronze: Path, lake_bucket: str) -> None:
    """Replace s3://<lake>/parity/bronze/ with the local fixture files."""
    s3, root = pafs.FileSystem.from_uri(f"s3://{lake_bucket}/parity/bronze")
    s3.delete_dir_contents(root, missing_dir_ok=True)
    pafs.copy_files(
        str(local_bronze),
        root,
        source_filesystem=pafs.LocalFileSystem(),
        destination_filesystem=s3,
    )


def clone_bronze_tables(glue, lake_bucket: str) -> None:
    """Copies of the Glue bronze tables (Terraform's) pointing at the parity files."""
    from ingestion.catalog import bronze_tables

    database = f"{PREFIX}bronze"
    with contextlib.suppress(glue.exceptions.AlreadyExistsException):
        glue.create_database(
            DatabaseInput={"Name": database, "Description": "make parity: fixture bronze"}
        )

    real_root, parity_root = f"s3://{lake_bucket}/bronze/", f"s3://{lake_bucket}/parity/bronze/"
    for name in bronze_tables():
        table = glue.get_table(DatabaseName="bronze", Name=name)["Table"]
        table_input = {key: table[key] for key in TABLE_INPUT_KEYS if key in table}
        storage = table_input["StorageDescriptor"]
        storage["Location"] = storage["Location"].replace(real_root, parity_root)
        parameters = table_input.get("Parameters", {})
        if "storage.location.template" in parameters:
            template = parameters["storage.location.template"]
            parameters["storage.location.template"] = template.replace(real_root, parity_root)
        with contextlib.suppress(glue.exceptions.EntityNotFoundException):
            glue.delete_table(DatabaseName=database, Name=name)
        glue.create_table(DatabaseName=database, TableInput=table_input)


def read_duckdb(path: Path, relations: dict[str, tuple[str, str]]) -> dict[str, pa.Table]:
    with duckdb.connect(str(path), read_only=True) as con:
        return {
            name: con.sql(f'select * from "{schema}"."{table}"').to_arrow_table()
            for name, (schema, table) in relations.items()
        }


def read_athena(
    relations: dict[str, tuple[str, str]], *, work_group: str, region: str
) -> dict[str, pa.Table]:
    import boto3
    from pyathena import connect
    from pyathena.arrow.cursor import ArrowCursor

    # UNLOAD to Parquet keeps types and NULLs, which Athena's CSV results lose (a NULL
    # string reads back as ''). It writes under the workgroup's results location.
    configuration = boto3.client("athena", region_name=region).get_work_group(WorkGroup=work_group)[
        "WorkGroup"
    ]["Configuration"]
    connection = connect(
        s3_staging_dir=configuration["ResultConfiguration"]["OutputLocation"],
        work_group=work_group,
        region_name=region,
        cursor_class=ArrowCursor,
    )
    cursor = connection.cursor(unload=True)
    glue = boto3.client("glue", region_name=region)
    tables = {}
    for name, (schema, table) in relations.items():
        cursor.execute(
            f'select {unload_select_list(glue, schema, table)} from "{schema}"."{table}"'
        )
        tables[name] = cursor.as_arrow()
    return tables


def build_both(work_dir: Path, *, lake_bucket: str, work_group: str, region: str) -> None:
    import boto3

    print("Fixture lake → DuckDB …", flush=True)
    local_bronze = ingest_fixtures(work_dir)
    (work_dir / "warehouse").mkdir()
    project = copy_project(work_dir)
    env = _dbt_env(work_dir)
    if not (project / "dbt_packages").exists():
        run_dbt(project, env, "deps")
    for args in (("build",), ("run",)):  # the second run takes the incremental path
        run_dbt(project, env, *args, "--target-path", "target/duckdb")

    print("Same files → Athena …", flush=True)
    upload_bronze(local_bronze, lake_bucket)
    clone_bronze_tables(boto3.client("glue", region_name=region), lake_bucket)
    env |= {
        "WORLDVISION_LAKE_URI": f"s3://{lake_bucket}/parity",
        "WORLDVISION_SCHEMA_PREFIX": PREFIX,
        "WORLDVISION_ATHENA_WORKGROUP": work_group,
        "AWS_REGION": region,
    }
    # --full-refresh leaves the tables with full_refresh: false alone, so a previous
    # parity run's rows would stay in them: drop them first.
    from serving.athena import Athena

    athena = Athena(work_group, boto3.client("athena", region_name=region))
    glue = boto3.client("glue", region_name=region)
    for schema, table in kept_relations(project, "target/duckdb"):
        with contextlib.suppress(glue.exceptions.EntityNotFoundException):
            glue.get_table(DatabaseName=f"{PREFIX}{schema}", Name=table)
            athena.run(f"drop table `{PREFIX}{schema}`.`{table}`")
    for args in (("build", "--full-refresh"), ("run",)):
        run_dbt(project, env, *args, "--target", "aws", "--target-path", "target/athena")


def _dbt_env(work_dir: Path) -> dict[str, str]:
    """The caller's environment for a DuckDB build of work_dir, without the Athena settings."""
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in ("WORLDVISION_LAKE_URI", "WORLDVISION_SCHEMA_PREFIX")
    }
    return env | {"WORLDVISION_DATA_DIR": str(work_dir)}


def compare_builds(work_dir: Path, *, work_group: str, region: str) -> list[Comparison]:
    print("Comparing …", flush=True)
    relations = model_relations(work_dir / "transform", "target/duckdb")
    duck = read_duckdb(work_dir / "warehouse" / "worldvision.duckdb", relations)
    athena_relations = {name: (PREFIX + schema, t) for name, (schema, t) in relations.items()}
    athena = read_athena(athena_relations, work_group=work_group, region=region)
    return [compare_tables(name, duck[name], athena[name]) for name in sorted(relations)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--work-dir", type=Path, help="keep the local builds here (default: a temporary directory)"
    )
    parser.add_argument(
        "--compare-only",
        action="store_true",
        help="skip the builds and compare the ones already in --work-dir and in Athena",
    )
    args = parser.parse_args(argv)
    if args.compare_only and args.work_dir is None:
        parser.error("--compare-only needs --work-dir")

    lake_uri = os.environ.get("WORLDVISION_LAKE_URI", "")
    if not lake_uri.startswith("s3://"):
        parser.error("set WORLDVISION_LAKE_URI=s3://<lake bucket> (make parity does it)")
    lake_bucket = lake_uri.removeprefix("s3://").split("/")[0]
    work_group = os.environ.get("WORLDVISION_ATHENA_WORKGROUP", "worldvision")
    region = os.environ.get("AWS_REGION", "eu-west-1")

    with contextlib.ExitStack() as stack:
        if args.work_dir is None:
            work_dir = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="parity-")))
        else:
            work_dir = args.work_dir.resolve()
        if not args.compare_only:
            shutil.rmtree(work_dir, ignore_errors=True)
            work_dir.mkdir(parents=True)
            build_both(work_dir, lake_bucket=lake_bucket, work_group=work_group, region=region)
        results = compare_builds(work_dir, work_group=work_group, region=region)

    for result in results:
        print(f"{'ok  ' if result.ok else 'DIFF'} {result.name} ({result.rows} rows)")
        for problem in result.problems:
            print(f"       {problem}")
    failed = [result.name for result in results if not result.ok]
    print(f"\n{len(results) - len(failed)} of {len(results)} relations identical.")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
