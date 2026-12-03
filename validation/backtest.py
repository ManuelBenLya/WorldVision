"""Validate the instability index against UCDP: ``make validate``.

Reads the warehouse (read-only) and prints a Markdown report. Definitions are fixed in
docs/index-methodology.md, "Validation protocol".
"""

from __future__ import annotations

import duckdb
import numpy as np
import pandas as pd

from ingestion.settings import get_settings

FIRST_MONTH, LAST_MONTH = "2026-02", "2026-10"
FIRST_WEEKLY_DAY = "2026-02-08"
MIN_SCORED_DAYS = 14
FLARE_MIN_DEATHS = 25
FLARE_RATIO = 2.0
ALERT_QUANTILE = 0.9
TOP_N = 10
# Defaults of the dbt vars.
ESCALATION_WEIGHTS = {"conflict_pillar": 0.45, "protest_pillar": 0.30, "sentiment_pillar": 0.25}
WEIGHT_ESCALATION = 0.5
WEIGHT_LETHALITY = 0.6
LETHALITY_MIN = 25
SHIFT = 0.1


def months(first: str, last: str) -> list[str]:
    return [str(p) for p in pd.period_range(first, last, freq="M")]


def shift_month(month: str, n: int) -> str:
    return str(pd.Period(month, freq="M") + n)


def spearman(a: pd.Series, b: pd.Series) -> float:
    return float(a.rank().corr(b.rank()))


def kendall_tau(a: np.ndarray, b: np.ndarray) -> float:
    """Kendall's tau-b. Quadratic, which is fine for a few hundred countries."""
    da = np.sign(a[:, None] - a[None, :])
    db = np.sign(b[:, None] - b[None, :])
    upper = np.triu_indices(len(a), k=1)
    da, db = da[upper], db[upper]
    denominator = np.sqrt(np.count_nonzero(da) * np.count_nonzero(db))
    return float((da * db).sum() / denominator) if denominator else float("nan")


def flare_ups(deaths: pd.DataFrame) -> pd.DataFrame:
    """Country-months with enough deaths and at least double the 3 previous months.

    ``deaths`` is indexed by country with one column per month, zeros included.
    """
    rows = []
    for month in months(FIRST_MONTH, LAST_MONTH):
        previous = deaths[[shift_month(month, -k) for k in (1, 2, 3)]].mean(axis=1)
        hit = (deaths[month] >= FLARE_MIN_DEATHS) & (deaths[month] >= FLARE_RATIO * previous)
        rows += [
            {"country": c, "month": month, "deaths": deaths.at[c, month], "previous": previous[c]}
            for c in deaths.index[hit]
        ]
    return pd.DataFrame(rows, columns=["country", "month", "deaths", "previous"])


def load(con: duckdb.DuckDBPyConnection) -> dict[str, pd.DataFrame]:
    index = con.sql("select * from marts.mart_country_instability").df()
    index["date_day"] = pd.to_datetime(index["date_day"])
    index["month"] = index["date_day"].dt.strftime("%Y-%m")
    deaths = con.sql(
        """
        select country_iso3 as country, strftime(date_start, '%Y-%m') as month,
               sum(fatalities_best)::bigint as deaths
        from staging.stg_ucdp__events
        where country_iso3 is not null and date_start >= date '2025-10-01'
          and date_trunc('month', date_start) = date_trunc('month', date_end)
        group by all
        """
    ).df()
    armed = con.sql(
        """
        select action_country_iso3 as country, strftime(date_added_day, '%Y-%m') as month,
               avg((category_key = 'armed_violence')::int) as armed_share
        from intermediate.int_events__categorized
        where not is_backdated and action_country_iso3 is not null
        group by all
        """
    ).df()
    population = con.sql(
        """
        select c.country_iso3 as country, c.country_name,
               coalesce(w.value, c.population) as population
        from marts.dim_country as c
        left join (
            select country_iso3, value from staging.stg_worldbank__indicators
            where indicator_id = 'SP.POP.TOTL'
            qualify row_number() over (partition by country_iso3 order by year desc) = 1
        ) as w using (country_iso3)
        """
    ).df()
    return {"index": index, "deaths": deaths, "armed": armed, "population": population}


def monthly_index(index: pd.DataFrame) -> pd.DataFrame:
    scored = index[index["coverage_ok"] & index["month"].between(FIRST_MONTH, LAST_MONTH)]
    grouped = scored.groupby(["country_iso3", "month"])
    out = grouped[["escalation_score", "conflict_pillar", "conflict_share"]].mean()
    out["days"] = grouped.size()
    out = out[out["days"] >= MIN_SCORED_DAYS].reset_index()
    out = out.rename(columns={"country_iso3": "country"})
    threshold = out.groupby("month")["escalation_score"].transform("quantile", ALERT_QUANTILE)
    # A zero threshold would alert every country that did not move.
    out["alert"] = (out["escalation_score"] >= threshold) & (out["escalation_score"] > 0)
    out["percentile"] = out.groupby("month")["escalation_score"].rank(pct=True) * 100
    return out


def convergent(monthly: pd.DataFrame, wide: pd.DataFrame, data: dict) -> list[str]:
    frame = monthly.merge(data["armed"], on=["country", "month"], how="left")
    frame = frame.merge(data["population"], on="country", how="left").dropna(subset=["population"])
    zero = pd.Series(0, index=wide.index)
    for column, offset in [("now", 0), ("p1", -1), ("p2", -2), ("p3", -3)]:
        frame[column] = [
            wide.get(shift_month(m, offset), zero).get(c, 0)
            for c, m in zip(frame["country"], frame["month"], strict=True)
        ]
    frame["level"] = frame["now"] / frame["population"]
    frame["change"] = (frame["now"] - frame[["p1", "p2", "p3"]].mean(axis=1)) / frame["population"]
    violent = frame[frame["country"].isin(wide.index[wide.max(axis=1) >= FLARE_MIN_DEATHS])]
    lines = [
        "### 1. Convergent validity (Spearman, country-months)",
        "",
        "| Signal | Deaths per capita | Same, violent countries only | Change in deaths |",
        "|---|---|---|---|",
    ]
    for label, column in [
        ("Conflict pillar", "conflict_pillar"),
        ("Escalation score", "escalation_score"),
        ("Conflict share (coercion + armed)", "conflict_share"),
        ("Raw armed-violence share (reference)", "armed_share"),
    ]:
        lines.append(
            f"| {label} | {spearman(frame[column], frame['level']):.2f} "
            f"| {spearman(violent[column], violent['level']):.2f} "
            f"| {spearman(frame[column], frame['change']):.2f} |"
        )
    lines += ["", f"n = {len(frame)} country-months; violent countries: {len(violent)}."]
    return lines


def detection(monthly: pd.DataFrame, flares: pd.DataFrame, index: pd.DataFrame) -> list[str]:
    alerts = {(r.country, r.month) for r in monthly.itertuples() if r.alert}
    scored = {(r.country, r.month) for r in monthly.itertuples()}

    def detected(country: str, month: str) -> bool:
        return (country, month) in alerts or (country, shift_month(month, -1)) in alerts

    evaluable = [
        (r.country, r.month) for r in flares.itertuples() if (r.country, r.month) in scored
    ]
    hits = sum(detected(*f) for f in evaluable)
    chance = np.mean([detected(*s) for s in scored])

    flare_set = set(zip(flares["country"], flares["month"], strict=True))

    def precedes_flare(country: str, month: str) -> bool:
        return (country, month) in flare_set or (country, shift_month(month, 1)) in flare_set

    weekly = weekly_rows(index)
    top = weekly.sort_values("escalation_score", ascending=False).groupby("date_day").head(TOP_N)
    precision = np.mean([precedes_flare(r.country_iso3, r.month) for r in top.itertuples()])
    base = np.mean([precedes_flare(r.country_iso3, r.month) for r in weekly.itertuples()])
    return [
        "### 2. Detection of UCDP flare-ups",
        "",
        f"- Flare-ups: {len(flares)}; in scored country-months: {len(evaluable)}; "
        f"in countries without a score: {len(flares) - len(evaluable)}.",
        f"- **Recall: {hits}/{len(evaluable)} = {hits / len(evaluable):.0%}** "
        f"(chance: {chance:.0%}).",
        f"- **Precision of the weekly top-{TOP_N}: {precision:.0%}** (chance: {base:.0%}), "
        f"{weekly['date_day'].nunique()} weeks.",
    ]


def weekly_rows(index: pd.DataFrame) -> pd.DataFrame:
    days = pd.date_range(FIRST_WEEKLY_DAY, pd.Period(LAST_MONTH, freq="M").end_time, freq="7D")
    return index[index["date_day"].isin(days) & index["escalation_score"].notna()]


def coverage_bias(index: pd.DataFrame) -> list[str]:
    weekly = weekly_rows(index).copy()
    weekly["conflict_count"] = weekly["conflict_share"] * weekly["incidents_7d"]
    columns = ["incidents_7d", "conflict_count", "escalation_score"]
    ranks = weekly.groupby("date_day")[columns].rank(ascending=False, method="min")
    ranks["country"] = weekly["country_iso3"]
    median = ranks.groupby("country")[columns].median()
    countries = weekly["country_iso3"].nunique()
    lines = [
        f"### 3. Coverage bias (median weekly rank out of up to {countries} countries)",
        "",
        "| Country | By incidents | By conflict incidents | By escalation score |",
        "|---|---|---|---|",
    ]
    for country in ("USA", "GBR", "IND"):
        r = median.loc[country]
        lines.append(f"| {country} | " + " | ".join(f"{r[c]:.0f}" for c in columns) + " |")
    return lines


def rank_0_100(values: pd.Series) -> pd.Series:
    """SQL percent_rank, scaled to 0-100."""
    return 100 * (values.rank(method="min") - 1) / max(values.count() - 1, 1)


def instability(day: pd.DataFrame, w_esc: float, w_leth: float, minimum: int) -> pd.Series:
    rate = day["fatalities_per_100k"].where(
        day["fatalities_365d"] >= minimum, day["fatalities_per_100k"] * 0
    )
    lethality = rank_0_100(rate)
    fragility = rank_0_100(-day["political_stability"])
    weight = lethality.notna() * w_leth + fragility.notna() * (1 - w_leth)
    risk = (lethality.fillna(0) * w_leth + fragility.fillna(0) * (1 - w_leth)) / weight
    return w_esc * day["escalation_score"] + (1 - w_esc) * risk


def escalation(day: pd.DataFrame, weights: dict[str, float]) -> pd.Series:
    return sum(day[column] * weight for column, weight in weights.items())


def sensitivity(index: pd.DataFrame) -> list[str]:
    weeks = weekly_rows(index)["date_day"].unique()
    days = [index[index["date_day"] == d] for d in weeks]

    def mean_tau(base, variant) -> float:
        taus = []
        for day in days:
            pair = pd.DataFrame({"a": base(day), "b": variant(day)})[
                day["escalation_score"].notna()
            ].dropna()
            taus.append(kendall_tau(pair["a"].to_numpy(), pair["b"].to_numpy()))
        return float(np.mean(taus))

    lines = [
        "### 4. Sensitivity (mean Kendall's tau against the default ranking)",
        "",
        "| Change | tau |",
        "|---|---|",
    ]
    for column in ESCALATION_WEIGHTS:
        for delta in (-SHIFT, SHIFT):
            changed = ESCALATION_WEIGHTS[column] + delta
            scale = (1 - changed) / (1 - ESCALATION_WEIGHTS[column])
            weights = {
                c: changed if c == column else w * scale for c, w in ESCALATION_WEIGHTS.items()
            }
            tau = mean_tau(
                lambda d: escalation(d, ESCALATION_WEIGHTS),
                lambda d, w=weights: escalation(d, w),
            )
            lines.append(f"| {column} weight {delta:+.1f} (escalation ranking) | {tau:.2f} |")

    def default(day):
        return instability(day, WEIGHT_ESCALATION, WEIGHT_LETHALITY, LETHALITY_MIN)

    variants = [
        (f"weight_escalation {d:+.1f}", (WEIGHT_ESCALATION + d, WEIGHT_LETHALITY, LETHALITY_MIN))
        for d in (-SHIFT, SHIFT)
    ]
    variants += [
        (f"weight_lethality {d:+.1f}", (WEIGHT_ESCALATION, WEIGHT_LETHALITY + d, LETHALITY_MIN))
        for d in (-SHIFT, SHIFT)
    ]
    variants += [
        (f"lethality_min_fatalities = {m}", (WEIGHT_ESCALATION, WEIGHT_LETHALITY, m))
        for m in (0, 100)
    ]
    for label, args in variants:
        tau = mean_tau(default, lambda d, a=args: instability(d, *a))
        lines.append(f"| {label} (instability ranking) | {tau:.2f} |")
    return lines


def episodes(monthly: pd.DataFrame, flares: pd.DataFrame, names: dict[str, str]) -> list[str]:
    values = monthly.set_index(["country", "month"])

    def cell(country: str, month: str) -> str:
        if (country, month) not in values.index:
            return "—"
        row = values.loc[(country, month)]
        mark = " **alert**" if row["alert"] else ""
        return f"{row['escalation_score']:.0f} (p{row['percentile']:.0f}){mark}"

    lines = [
        "### 5. The ten largest flare-ups",
        "",
        "Mean escalation score and its percentile among scored countries.",
        "",
        "| Country | Month | Deaths | Mean of previous 3 | Month before | Same month |",
        "|---|---|---|---|---|---|",
    ]
    for f in flares.nlargest(10, "deaths").itertuples():
        lines.append(
            f"| {names.get(f.country, f.country)} | {f.month} | {f.deaths:,} | {f.previous:,.0f} "
            f"| {cell(f.country, shift_month(f.month, -1))} | {cell(f.country, f.month)} |"
        )
    return lines


def report(data: dict[str, pd.DataFrame]) -> str:
    wide = data["deaths"].pivot_table(
        index="country", columns="month", values="deaths", aggfunc="sum", fill_value=0
    )
    wide = wide.reindex(columns=months(shift_month(FIRST_MONTH, -3), LAST_MONTH), fill_value=0)
    flares = flare_ups(wide)
    monthly = monthly_index(data["index"])
    names = dict(
        zip(data["population"]["country"], data["population"]["country_name"], strict=True)
    )
    sections = [
        convergent(monthly, wide, data),
        detection(monthly, flares, data["index"]),
        coverage_bias(data["index"]),
        sensitivity(data["index"]),
        episodes(monthly, flares, names),
    ]
    return "\n\n".join("\n".join(s) for s in sections)


def main() -> None:
    con = duckdb.connect(str(get_settings().warehouse_path), read_only=True)
    con.execute("set memory_limit = '4GB'")
    try:
        data = load(con)
    finally:
        con.close()
    print(report(data))


if __name__ == "__main__":
    main()
