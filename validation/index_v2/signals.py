"""Daily index signals of a lake too long for the warehouse, one month at a time.

The same rules as ``fct_events`` and ``int_country_daily_signals`` (deduplicated events,
no backdated ones, incidents), plus the incidents of armed violence alone. ``check``
compares them with a warehouse built by dbt, which must match exactly.
"""

from __future__ import annotations

import sys
from pathlib import Path

import duckdb
import pandas as pd

QUERY = """
with typed as (
    select try_cast(GLOBALEVENTID as bigint) as event_id,
           cast(try_strptime(SQLDATE, '%Y%m%d') as date) as event_date,
           try_strptime(DATEADDED, '%Y%m%d%H%M%S') as date_added,
           EventCode, EventRootCode, Actor1Code, Actor2Code,
           ActionGeo_FullName, ActionGeo_CountryCode,
           try_cast(NumArticles as integer) as num_articles,
           try_cast(GoldsteinScale as double) as goldstein,
           try_cast(AvgTone as double) as tone,
           _ingested_at as ingested_at, _source_file as source_file
    from read_parquet({files}, hive_partitioning = false, union_by_name = true)
),
events as (
    select * from typed
    where event_id is not null
    qualify row_number() over (
        partition by event_id order by ingested_at desc, date_added desc, source_file desc
    ) = 1
),
incidents as (
    select f.country_iso3, cast(e.date_added as date) as event_day,
           max((c.category_key in ('coercion', 'armed_violence'))::int) as is_conflict,
           max((c.category_key = 'armed_violence')::int) as is_armed,
           max((c.category_key = 'protest')::int) as is_protest,
           sum(num_articles) as articles,
           sum(goldstein * num_articles) as goldstein_x_articles,
           sum(tone * num_articles) as tone_x_articles,
           max(ingested_at) as max_ingested_at
    from events as e
    join fips as f on e.ActionGeo_CountryCode = f.fips_code
    left join categories as c on e.EventRootCode = c.event_root_code
    where f.country_iso3 is not null
      and not (e.event_date < cast(e.date_added as date) - interval 30 day)
    group by f.country_iso3, cast(e.date_added as date),
             EventCode, Actor1Code, Actor2Code, ActionGeo_FullName
)
select country_iso3, event_day,
       count(*)::bigint as incidents,
       coalesce(sum(is_conflict), 0)::bigint as conflict_incidents,
       coalesce(sum(is_protest), 0)::bigint as protest_incidents,
       sum(articles)::bigint as articles,
       sum(goldstein_x_articles)::double as goldstein_x_articles,
       sum(tone_x_articles)::double as tone_x_articles,
       max(max_ingested_at) as max_ingested_at,
       coalesce(sum(is_armed), 0)::bigint as armed_incidents
from incidents
group by country_iso3, event_day
"""


def connect(warehouse: Path) -> duckdb.DuckDBPyConnection:
    """An in-memory database with the two lookups of the dbt project's warehouse."""
    con = duckdb.connect()
    con.execute("set memory_limit = '2500MB'; set threads = 4")
    con.execute(f"attach '{warehouse}' as wh (read_only)")
    con.execute(
        "create table fips as select fips_code, country_iso3 from wh.intermediate.int_fips_to_iso3"
    )
    con.execute(
        "create table categories as select event_root_code, category_key "
        "from wh.reference.ref_event_categories"
    )
    return con


def month_signals(con: duckdb.DuckDBPyConnection, lake: Path, month: str) -> pd.DataFrame:
    days = sorted((lake / "bronze" / "gdelt_events").glob(f"date={month}-*"))
    files = [f"{day}/*.parquet" for day in days if any(day.glob("*.parquet"))]
    if not files:
        raise SystemExit(f"No events of {month} in {lake}")
    return con.execute(QUERY.format(files=files)).df()


def build(warehouse: Path, lake: Path, out: Path, first: str, last: str) -> None:
    out.mkdir(parents=True, exist_ok=True)
    con = connect(warehouse)
    for period in pd.period_range(first, last, freq="M"):
        target = out / f"{period}.parquet"
        if target.exists():
            continue
        frame = month_signals(con, lake, str(period))
        frame.to_parquet(target.with_suffix(".tmp"))
        target.with_suffix(".tmp").rename(target)
        print(period, len(frame), "country-days", frame["event_day"].nunique(), "days", flush=True)


def check(warehouse: Path, lake: Path, month: str) -> None:
    con = connect(warehouse)
    ours = month_signals(con, lake, month)
    con.register("ours", ours)
    columns = "incidents, conflict_incidents, protest_incidents, articles"
    n, same, worst = con.execute(
        f"""
        with dbt as (
            select * from wh.intermediate.int_country_daily_signals
            where strftime(event_day, '%Y-%m') = '{month}'
        )
        select count(*),
               count(*) filter (where (o.{columns.replace(", ", ", o.")})
                                      is not distinct from (d.{columns.replace(", ", ", d.")})),
               max(greatest(abs(o.goldstein_x_articles - d.goldstein_x_articles),
                            abs(o.tone_x_articles - d.tone_x_articles)))
        from dbt as d full join ours as o using (country_iso3, event_day)
        """
    ).fetchall()[0]
    print(f"{month}: {same} of {n} country-days equal, largest float difference {worst:.2g}")


if __name__ == "__main__":
    command, *args = sys.argv[1:]
    if command == "check":
        check(Path(args[0]), Path(args[1]), args[2])
    else:
        build(Path(args[0]), Path(args[1]), Path(args[2]), args[3], args[4])
