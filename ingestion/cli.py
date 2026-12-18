"""Pipeline CLI: ``worldvision --help``."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from pathlib import Path
from typing import Annotated

import typer

from ingestion import geonames, ucdp
from ingestion.gdelt import core
from ingestion.gdelt.events import EVENTS
from ingestion.gdelt.gkg import GKG
from ingestion.reference import refresh_seeds
from ingestion.settings import get_settings
from ingestion.worldbank import fetch_indicators, load_file

app = typer.Typer(help="WorldVision: data pipeline on world events.")
gdelt_app = typer.Typer(help="GDELT 2.0 ingestion (Events and GKG).")
ref_app = typer.Typer(help="Reference data (dbt seeds).")
serving_app = typer.Typer(help="Serving layer for the dashboard.")
wb_app = typer.Typer(help="World Bank indicators.")
app.add_typer(gdelt_app, name="gdelt")
app.add_typer(wb_app, name="worldbank")
ucdp_app = typer.Typer(help="UCDP georeferenced events.")
app.add_typer(ucdp_app, name="ucdp")
geonames_app = typer.Typer(help="GeoNames cities: the gazetteer of map headlines.")
app.add_typer(geonames_app, name="geonames")
app.add_typer(ref_app, name="reference")
app.add_typer(serving_app, name="serving")
headlines_app = typer.Typer(help="Map headlines read by an LLM on Bedrock (ADR-0011).")
app.add_typer(headlines_app, name="headlines")
stories_app = typer.Typer(help="Map stories about the same event, grouped (ADR-0012).")
app.add_typer(stories_app, name="stories")

SEEDS_DIR = Path(__file__).resolve().parent.parent / "transform" / "seeds"


class FeedName(StrEnum):
    events = "events"
    gkg = "gkg"


FEEDS = {FeedName.events: EVENTS, FeedName.gkg: GKG}
FeedOption = Annotated[FeedName, typer.Option("--feed", "-f", help="GDELT file type.")]


@app.callback()
def _main(verbose: Annotated[bool, typer.Option("--verbose", "-v")] = False) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s | %(message)s",
    )


def _echo(payload: dict) -> None:
    typer.echo(json.dumps(payload, default=str, ensure_ascii=False))


@gdelt_app.command("latest")
def gdelt_latest(feed: FeedOption = FeedName.events, overwrite: bool = False) -> None:
    """Ingest the latest slot announced in lastupdate.txt (MD5-verified)."""
    r = core.ingest_latest(FEEDS[feed], get_settings(), overwrite=overwrite)
    _echo({"feed": r.feed, "slot": r.slot, "status": r.status, "rows": r.rows})


@gdelt_app.command("backfill")
def gdelt_backfill(
    feed: FeedOption = FeedName.events,
    days: Annotated[float | None, typer.Option(help="Days back from now.")] = None,
    start: Annotated[datetime | None, typer.Option(help="Start (UTC), e.g. 2026-11-01")] = None,
    end: Annotated[datetime | None, typer.Option(help="Exclusive end (UTC). Default: now.")] = None,
    overwrite: bool = False,
) -> None:
    """Backfill a time range. Idempotent: skips existing slots unless --overwrite."""
    end_ts = core.to_utc(end) if end else datetime.now(UTC)
    if start:
        start_ts = core.to_utc(start)
    elif days:
        start_ts = end_ts - timedelta(days=days)
    else:
        raise typer.BadParameter("Pass --days or --start")
    results = core.ingest_slots(
        FEEDS[feed], core.iter_slots(start_ts, end_ts), get_settings(), overwrite=overwrite
    )
    summary = core.summarize(results)
    _echo({"feed": feed.value, "start": start_ts, "end": end_ts, **summary})
    if summary["failed"]:
        typer.echo("Some slots failed to download: run the same command again.", err=True)
        raise typer.Exit(code=1)


@gdelt_app.command("load-file")
def gdelt_load_file(path: Path, feed: FeedOption = FeedName.events) -> None:
    """Load a local file (ZIP or CSV) into bronze. Used by tests and CI."""
    r = core.ingest_file(FEEDS[feed], path, get_settings())
    _echo({"feed": r.feed, "slot": r.slot, "rows": r.rows, "invalid_rows": r.invalid_rows})


@wb_app.command("fetch")
def worldbank_fetch() -> None:
    """Snapshot population and political stability for every country into bronze."""
    _echo(fetch_indicators(get_settings()))


@wb_app.command("load-file")
def worldbank_load_file(path: Path) -> None:
    """Load saved API rows (JSON) into bronze. Used by tests and CI."""
    _echo({"rows": load_file(path, get_settings())})


@ucdp_app.command("fetch")
def ucdp_fetch(overwrite: bool = False) -> None:
    """Download the final and candidate releases not yet in bronze."""
    _echo(ucdp.fetch_releases(get_settings(), overwrite=overwrite))


@ucdp_app.command("load-file")
def ucdp_load_file(path: Path) -> None:
    """Load a local release file into bronze. Used by tests and CI."""
    _echo({"rows": ucdp.load_file(path, get_settings())})


@geonames_app.command("fetch")
def geonames_fetch(overwrite: bool = False) -> None:
    """Download this month's GeoNames cities (1,000 people or more) unless bronze has it."""
    _echo(geonames.fetch_cities(get_settings(), overwrite=overwrite))


@geonames_app.command("load-file")
def geonames_load_file(path: Path, month: str = "2026-12") -> None:
    """Load a local cities dump into bronze. Used by tests and CI."""
    _echo({"rows": geonames.load_file(path, get_settings(), month)})


@ref_app.command("refresh")
def reference_refresh(seeds_dir: Path = SEEDS_DIR) -> None:
    """Download GeoNames, CAMEO and Natural Earth and regenerate the reference seeds."""
    _echo(refresh_seeds(seeds_dir))


@serving_app.command("export")
def serving_export() -> None:
    """Export the serving tables to a new run in data/serving and switch its manifest."""
    from serving.contract import summary
    from serving.export import export_marts

    _echo(summary(export_marts(get_settings())))


@headlines_app.command("classify")
def headlines_classify(
    limit: Annotated[int | None, typer.Option(help="Stories at most (default: settings).")] = None,
) -> None:
    """Label the local warehouse's pending map stories with Bedrock (AWS_PROFILE).

    Then rebuild the map: dbt run -s mart_map_stories+
    """
    import duckdb

    from enrichment.headlines import MODELS, PENDING_SQL, HeadlineClassifier, classify_pending

    settings = get_settings()
    sql = PENDING_SQL.format(schema="intermediate", limit=limit or settings.classify_max_stories)
    with duckdb.connect(str(settings.warehouse_path), read_only=True) as con:
        pending = con.sql(sql).fetchall()
    classifier = HeadlineClassifier(
        MODELS[settings.classify_model], max_usd=settings.classify_max_usd
    )
    _echo(classify_pending(pending, settings.lake, classifier))


@headlines_app.command("load-file")
def headlines_load_file(path: Path) -> None:
    """Load labels from a CSV (story_key, title, news_type, country_iso3) into bronze. Used
    by tests and CI."""
    from enrichment.headlines import load_file as load_labels

    _echo({"file": load_labels(path, get_settings().lake)})


@stories_app.command("group")
def stories_group(
    limit: Annotated[int | None, typer.Option(help="Stories at most (default: settings).")] = None,
) -> None:
    """Group the local warehouse's pending map stories by event, with Bedrock (AWS_PROFILE).

    Then rebuild the map: dbt run -s mart_map_stories+ mart_map_story_events+
    """
    import duckdb

    from enrichment.story_groups import PENDING_SQL, Embedder, group_pending

    settings = get_settings()
    sql = PENDING_SQL.format(schema="intermediate", limit=limit or settings.group_max_stories)
    with duckdb.connect(str(settings.warehouse_path), read_only=True) as con:
        pending = con.sql(sql).fetchall()
    _echo(group_pending(pending, settings.lake, Embedder(max_usd=settings.group_max_usd)))


@stories_app.command("load-file")
def stories_load_file(path: Path) -> None:
    """Load story groups from a CSV (story_key, title, group_key, similarity, first_seen)
    into bronze, without vectors. Used by tests and CI."""
    from enrichment.story_groups import load_file as load_groups

    _echo({"file": load_groups(path, get_settings().lake)})


if __name__ == "__main__":
    app()
