"""Choose the violence risk formula, then test it once (PROTOCOL.md).

``develop`` reads nothing after 2023. ``test`` runs only with the formula committed, and
only once: it refuses when its report already exists.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

from validation.backtest import MIN_SCORED_DAYS, months, shift_month
from validation.index_v2 import model

HERE = Path(__file__).parent
FORMULA = HERE / "formula.json"
DEVELOPMENT = ("2021-01", "2023-11")
TEST = ("2024-01", "2025-12")
ALERT_SHARE = 0.10
MIN_RECALL, MIN_PRECISION = 0.60, 0.25
SAMPLES = 2000
FIRST_SIGNALS = "2020-09-10"  # the 28-day terms need 112 days before the first one scored
FIRST_DEATHS = "2019-10"


def load(warehouse: Path, first: str, last: str) -> tuple[pd.DataFrame, int]:
    """One row per scored country and day of the period, for every candidate's news terms,
    and the number of flare-ups of the period, in scored countries or not.

    Nothing after the period is read, except the deaths of the month after it, which the
    target of the last month needs.
    """
    con = duckdb.connect(str(warehouse), read_only=True)
    con.execute("set memory_limit = '3GB'")
    end = str(pd.Period(last, freq="M").end_time.date())
    signals = con.execute(
        "select country_iso3, event_day, incidents, conflict_incidents, armed_incidents "
        "from intermediate.int_country_daily_signals where event_day between ? and ?",
        [FIRST_SIGNALS, end],
    ).df()
    scores = con.execute(
        "select country_iso3 as country, date_day as day, escalation_score "
        "from marts.mart_country_instability "
        "where coverage_ok and date_day between ? and ?",
        [f"{first}-01", end],
    ).df()
    deaths = con.execute(
        """
        select country_iso3 as country, strftime(date_start, '%Y-%m') as "month",
               sum(fatalities_best)::bigint as deaths
        from staging.stg_ucdp__events
        where country_iso3 is not null
          and date_trunc('month', date_start) = date_trunc('month', date_end)
          and strftime(date_start, '%Y-%m') between ? and ?
        group by all
        """,
        [FIRST_DEATHS, shift_month(last, 1)],
    ).df()
    stability = con.execute(
        "select country_iso3 as country, year, value from staging.stg_worldbank__indicators "
        "where indicator_id = 'GOV_WGI_PV.EST' and value is not null"
    ).df()
    con.close()

    dense = model.dense_calendar(signals)
    scores["day"] = pd.to_datetime(scores["day"])
    scores["month"] = scores["day"].dt.strftime("%Y-%m")
    days = scores.groupby(["country", "month"])["day"].transform("size")
    scores = scores[days >= MIN_SCORED_DAYS]
    countries = sorted(set(dense.index.get_level_values("country")) | set(deaths["country"]))
    wide = deaths.pivot_table(index="country", columns="month", values="deaths", aggfunc="sum")
    wide = wide.reindex(
        index=countries, columns=months(FIRST_DEATHS, shift_month(last, 1)), fill_value=0
    ).fillna(0)
    monthly = model.month_terms(wide, stability, months(first, last))
    frame = scores.merge(monthly, on=["country", "month"], how="left")
    for candidate in model.CANDIDATES:
        terms = model.news_terms(dense, candidate).add_prefix(f"{candidate.name}:")
        frame = frame.merge(terms, left_on=["country", "day"], right_index=True, how="left")
    require_complete(frame)
    return frame, int(monthly["flare"].sum())


def require_complete(frame: pd.DataFrame) -> None:
    """Stop before any result: a day without a term would be scored as missing, in silence."""
    gaps = frame.isna().sum()
    if gaps.any():
        raise SystemExit(f"Days without a value: {gaps[gaps > 0].to_dict()}")


def with_news(frame: pd.DataFrame, candidate: str) -> pd.DataFrame:
    return frame.assign(**{t: frame[f"{candidate}:{t}"] for t in model.NEWS_TERMS})


def weekly(frame: pd.DataFrame) -> pd.DataFrame:
    """Every seventh day: consecutive days share most of their window."""
    return frame[(frame["day"] - frame["day"].min()).dt.days % 7 == 0]


def by_month(frame: pd.DataFrame, scores: dict[str, np.ndarray]) -> pd.DataFrame:
    """Mean of each score per country and month, with the month's facts."""
    keys = ["country", "month"]
    facts = ["flare", "target", "known_3m", "known_12m"]
    grouped = frame.assign(**scores).groupby(keys)
    return grouped[list(scores)].mean().join(grouped[facts].first()).reset_index()


def alerts(monthly: pd.DataFrame, score: str) -> pd.Series:
    """The top 10% of each month's countries, rounded up. Ties: alphabetical order."""
    ordered = monthly.sort_values(["month", score, "country"], ascending=[True, False, True])
    rank = ordered.groupby("month").cumcount()
    size = ordered.groupby("month")["country"].transform("size")
    return (rank < np.ceil(ALERT_SHARE * size)).reindex(monthly.index)


def detections(monthly: pd.DataFrame, score: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Flare-ups with ``hit`` (detected or not) and alerts with ``hit`` (right or not)."""
    alerted = monthly[alerts(monthly, score)]
    known = set(zip(alerted["country"], alerted["month"], strict=True))
    events = monthly[monthly["flare"]].copy()
    events["hit"] = [
        (c, m) in known or (c, shift_month(m, -1)) in known
        for c, m in zip(events["country"], events["month"], strict=True)
    ]
    return events, alerted.assign(hit=alerted["target"])


def average_precision(target: pd.Series, score: pd.Series) -> float:
    ordered = target.to_numpy(bool)[np.argsort(-score.to_numpy(), kind="stable")]
    hits = np.cumsum(ordered)
    return float((hits / np.arange(1, len(ordered) + 1))[ordered].mean())


def difference_interval(monthly: pd.DataFrame, ours: str, theirs: str) -> tuple[float, ...]:
    """Difference in the share of flare-ups detected, with its 95% bootstrap interval."""
    a, _ = detections(monthly, ours)
    b, _ = detections(monthly, theirs)
    pairs = pd.DataFrame(
        {"country": a["country"], "d": a["hit"].astype(int) - b["hit"].astype(int)}
    )
    per = pairs.groupby("country")["d"].agg(["sum", "size"]).to_numpy(float)
    picks = np.random.default_rng(0).integers(0, len(per), (SAMPLES, len(per)))
    sums = per[picks].sum(axis=1)
    low, high = np.quantile(sums[:, 0] / sums[:, 1], [0.025, 0.975])
    return float(pairs["d"].mean()), float(low), float(high)


def summary(monthly: pd.DataFrame, score: str) -> str:
    events, alerted = detections(monthly, score)
    return (
        f"{events['hit'].sum()}/{len(events)} = {events['hit'].mean():.0%} "
        f"| {alerted['hit'].sum()}/{len(alerted)} = {alerted['hit'].mean():.0%} "
        f"| {average_precision(monthly['target'], monthly[score]):.2f}"
    )


HEADER = [
    "| Method | Flare-ups detected | Right alerts | Average precision |",
    "|---|---|---|---|",
]


def develop(warehouse: Path) -> None:
    frame, _ = load(warehouse, *DEVELOPMENT)
    year = frame["month"].str[:4]
    held_out: dict[str, np.ndarray] = {}
    for terms, prefix in [(model.TERMS, ""), (UCDP_ONLY, "no_news")]:
        for candidate in model.CANDIDATES if not prefix else model.CANDIDATES[:1]:
            data = with_news(frame, candidate.name)
            scores = np.full(len(data), np.nan)
            for y in sorted(year.unique()):
                near = data["month"].isin([f"{int(y) - 1}-12", f"{int(y) + 1}-01"])
                train = weekly(data[(year != y) & ~near])
                formula = model.fit(train, candidate.name, terms)
                scores[(year == y).to_numpy()] = formula.predict(data[year == y])
            held_out[prefix or candidate.name] = scores
    held_out["v1"] = frame["escalation_score"].to_numpy()
    monthly = by_month(frame, held_out)
    precision = {
        c.name: np.mean(
            [
                average_precision(g["target"], g[c.name])
                for _, g in monthly.groupby(monthly["month"].str[:4])
            ]
        )
        for c in model.CANDIDATES
    }
    best = max(precision.values())
    chosen = next(c for c in model.CANDIDATES if precision[c.name] >= best - model.TIE)
    ucdp = max(("known_3m", "known_12m"), key=lambda s: detections(monthly, s)[0]["hit"].mean())
    formula = model.fit(weekly(with_news(frame, chosen.name)), chosen.name)
    no_news = model.fit(weekly(with_news(frame, chosen.name)), chosen.name, UCDP_ONLY)
    FORMULA.write_text(
        json.dumps(
            {"formula": formula.to_dict(), "no_news": no_news.to_dict(), "ucdp": ucdp}, indent=2
        )
        + "\n"
    )
    print("\n".join(HEADER))
    for name in [*(c.name for c in model.CANDIDATES), "no_news", "v1", "known_3m", "known_12m"]:
        print(f"| {name} | {summary(monthly, name)} |")
    print("mean average precision by year:", {k: round(float(v), 3) for k, v in precision.items()})
    print("chosen:", chosen.name, "| UCDP alone:", ucdp)
    for term, weight in zip(formula.terms, formula.weights, strict=True):
        print(f"  {term:12s} {weight:+.2f}")


UCDP_ONLY = ("deaths_3m", "deaths_12m", "fragility")


def read_formula(data: dict) -> model.Formula:
    return model.Formula(**{k: tuple(v) if isinstance(v, list) else v for k, v in data.items()})


def committed() -> str:
    """The commit of the formula. Fails if the exam's files have uncommitted changes."""
    git = lambda *a: subprocess.run(  # noqa: E731
        ["git", "-C", str(HERE), *a], check=True, capture_output=True, text=True
    ).stdout.strip()
    if not FORMULA.exists() or git("status", "--porcelain", "--", "."):
        raise SystemExit("Commit the formula and the code of the exam before running it.")
    return git("log", "-1", "--format=%h", "--", str(FORMULA))


def test(warehouse: Path, report: Path) -> None:
    if report.exists():
        raise SystemExit(f"The test has already run: {report}")
    commit = committed()
    saved = json.loads(FORMULA.read_text())
    formula, no_news = read_formula(saved["formula"]), read_formula(saved["no_news"])
    frame, all_flares = load(warehouse, *TEST)
    frame = with_news(frame, formula.candidate)
    monthly = by_month(
        frame,
        {
            "v2": formula.predict(frame),
            "no_news": no_news.predict(frame),
            "v1": frame["escalation_score"].to_numpy(),
        },
    )
    ucdp = saved["ucdp"]
    lines = [f"Formula of commit {commit}, months {TEST[0]} to {TEST[1]}.", "", *HEADER]
    lines += [f"| {n} | {summary(monthly, n)} |" for n in ("v2", "v1", ucdp, "no_news")]
    events, alerted = detections(monthly, "v2")
    recall, right = events["hit"].mean(), alerted["hit"].mean()
    versus = {n: difference_interval(monthly, "v2", n) for n in ("v1", ucdp, "no_news")}
    lines += ["", "| v2 minus | Flare-ups detected | 95% interval |", "|---|---|---|"]
    lines += [f"| {n} | {d:+.0%} | {lo:+.0%} to {hi:+.0%} |" for n, (d, lo, hi) in versus.items()]
    checks = {
        f"detects at least {MIN_RECALL:.0%}": recall >= MIN_RECALL,
        f"at least {MIN_PRECISION:.0%} of alerts right": right >= MIN_PRECISION,
        "above v1": versus["v1"][1] > 0,
        "above UCDP alone": versus[ucdp][1] > 0,
    }
    lines += ["", *(f"- {k}: {'yes' if v else 'NO'}" for k, v in checks.items())]
    lines += [f"- **{'PASS' if all(checks.values()) else 'FAIL'}**", ""]
    lines += ["| Part | v2 | v1 | UCDP alone |", "|---|---|---|---|"]
    parts = {
        "New violence (under 25 known deaths)": lambda e: e["known_12m"] < 25,
        "Other flare-ups": lambda e: e["known_12m"] >= 25,
        "2024": lambda e: e["month"].str.startswith("2024"),
        "2025": lambda e: e["month"].str.startswith("2025"),
    }
    for label, pick in parts.items():
        cells = []
        for name in ("v2", "v1", ucdp):
            part = detections(monthly, name)[0]
            part = part[pick(part)]
            cells.append(f"{part['hit'].sum()}/{len(part)}")
        lines.append(f"| {label} | {' | '.join(cells)} |")
    bins = pd.cut(monthly["v2"], [0, 0.02, 0.05, 0.1, 0.2, 0.4, 1])
    lines += ["", "| Predicted | Country-months | Mean predicted | Happened |", "|---|---|---|---|"]
    for label, g in monthly.groupby(bins, observed=True):
        lines.append(f"| {label} | {len(g)} | {g['v2'].mean():.0%} | {g['target'].mean():.0%} |")
    unscored = all_flares - len(events)
    lines += ["", f"Flare-ups of countries without a score that month: {unscored}."]
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text("\n".join(lines) + "\n")
    monthly.to_parquet(report.with_suffix(".parquet"))
    print(report.read_text())


if __name__ == "__main__":
    if sys.argv[1] == "develop":
        develop(Path(sys.argv[2]))
    elif sys.argv[1] == "test":
        test(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        raise SystemExit("Usage: exam develop WAREHOUSE | exam test WAREHOUSE REPORT")
