"""Fit the violence risk formula and test it once (PROTOCOL.md).

``fit`` reads nothing after 2023. ``test`` runs only with the formula committed, and only
once: it refuses when its report already exists. ``live`` repeats the figures on the months
of 2026, with provisional deaths.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

from validation.backtest import months, shift_month
from validation.index_v2.model import PUBLICATION_LAG, WGI_LAG, Formula, fit, known_deaths

HERE = Path(__file__).parent
FORMULA = HERE / "formula.json"
RESULTS = HERE / "RESULTS.md"
TERMS = ("deaths_3m", "deaths_12m", "fragility")
FIT = ("2012-01", "2023-11")
TEST = ("2024-01", "2025-12")
LIVE = ("2026-02", "2026-10")
VIOLENT = 25  # deaths in a month
MARKED = 0.5
MIN_RIGHT, MIN_DETECTED, MAX_GAP = 0.80, 0.80, 0.15
BANDS, MIN_BAND = [0, 0.05, 0.2, 0.5, 0.8, 1], 50
SAMPLES = 2000


def read(warehouse: Path, last: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Deaths per country and month up to the month after ``last``, and the World Bank's
    stability estimates."""
    con = duckdb.connect(str(warehouse), read_only=True)
    deaths = con.execute(
        """
        select country_iso3 as country, strftime(date_start, '%Y-%m') as "month",
               sum(fatalities_best)::bigint as deaths
        from staging.stg_ucdp__events
        where country_iso3 is not null
          and date_trunc('month', date_start) = date_trunc('month', date_end)
          and strftime(date_start, '%Y-%m') <= ?
        group by all
        """,
        [shift_month(last, 1)],
    ).df()
    stability = con.execute(
        "select country_iso3 as country, year, value from staging.stg_worldbank__indicators "
        "where indicator_id = 'GOV_WGI_PV.EST' and value is not null and year <= ?",
        [int(last[:4]) - WGI_LAG],
    ).df()
    con.close()
    if deaths["month"].max() != shift_month(last, 1):
        raise SystemExit(f"No deaths of {shift_month(last, 1)}, which the target needs.")
    return deaths, stability


def country_months(
    deaths: pd.DataFrame, stability: pd.DataFrame, first: str, last: str
) -> pd.DataFrame:
    """One row per country and month, with the terms, the target and the simple rule's fact."""
    columns = months(shift_month(first, -PUBLICATION_LAG - 11), shift_month(last, 1))
    wide = deaths.pivot_table(index="country", columns="month", values="deaths", aggfunc="sum")
    wide = wide.reindex(index=sorted(stability["country"].unique()), columns=columns).fillna(0)
    parts = []
    for month in months(first, last):
        known = stability[stability["year"] <= int(month[:4]) - WGI_LAG]
        latest = known.sort_values("year").groupby("country")["value"].last()
        now = wide[[month, shift_month(month, 1)]].max(axis=1)
        parts.append(
            pd.DataFrame(
                {
                    "month": month,
                    "known_1m": known_deaths(wide, month, 1),
                    "known_3m": known_deaths(wide, month, 3),
                    "deaths_3m": np.log1p(known_deaths(wide, month, 3)),
                    "deaths_12m": np.log1p(known_deaths(wide, month, 12)),
                    "fragility": -latest.reindex(wide.index),
                    "target": now >= VIOLENT,
                }
            )
            .dropna(subset=["fragility"])
            .rename_axis("country")
            .reset_index()
        )
    return pd.concat(parts, ignore_index=True)


def shares(marked: pd.Series, target: pd.Series) -> tuple[float, float]:
    """Share of the marked that are right, and of the violent that are marked."""
    return float(target[marked].mean()), float(marked[target].mean())


def cell(marked: pd.Series, target: pd.Series) -> str:
    hits = int((marked & target).sum())
    right, detected = shares(marked, target)
    return f"{hits}/{int(marked.sum())} = {right:.0%} | {hits}/{int(target.sum())} = {detected:.0%}"


def bands(frame: pd.DataFrame) -> pd.DataFrame:
    groups = frame.groupby(pd.cut(frame["risk"], BANDS), observed=True)
    table = groups.agg(n=("risk", "size"), predicted=("risk", "mean"), happened=("target", "mean"))
    return table.assign(gap=(table["predicted"] - table["happened"]).abs())


def interval(country: pd.Series, value: pd.Series) -> tuple[float, float, float]:
    """Mean with its 95% interval, resampling whole countries."""
    per = value.astype(float).groupby(country).agg(["sum", "size"]).to_numpy()
    picks = np.random.default_rng(0).integers(0, len(per), (SAMPLES, len(per)))
    sums = per[picks].sum(axis=1)
    low, high = np.quantile(sums[:, 0] / sums[:, 1], [0.025, 0.975])
    return float(value.astype(float).mean()), float(low), float(high)


def score(frame: pd.DataFrame, saved: dict) -> pd.DataFrame:
    formula = Formula(
        **{k: tuple(v) if isinstance(v, list) else v for k, v in saved["formula"].items()}
    )
    quiet, violent = saved["simple_rule"]
    rule = np.where(frame["known_1m"] >= VIOLENT, violent, quiet)
    return frame.assign(risk=formula.predict(frame), rule=rule)


def figures(frame: pd.DataFrame) -> tuple[list[str], dict[str, bool]]:
    """The tables of a period and whether each part of the criterion is met."""
    marked, target = frame["risk"] >= MARKED, frame["target"]
    right, detected = shares(marked, target)
    table = bands(frame)
    error = {n: (frame[n] - target) ** 2 for n in ("risk", "rule")}
    gain, low, high = interval(frame["country"], error["rule"] - error["risk"])
    checks = {
        f"at least {MIN_RIGHT:.0%} of the marked are right": right >= MIN_RIGHT,
        f"at least {MIN_DETECTED:.0%} of the violent are marked": detected >= MIN_DETECTED,
        f"every band within {MAX_GAP * 100:.0f} points": bool(
            (table.loc[table["n"] >= MIN_BAND, "gap"] <= MAX_GAP).all()
        ),
        "smaller error than the simple rule": low > 0,
    }
    lines = [
        f"{len(frame)} country-months, {int(target.sum())} with the target ({target.mean():.0%}).",
        "",
        "| Method | Marked that are right | Violent that are marked | Mean squared error |",
        "|---|---|---|---|",
        f"| Violence risk | {cell(marked, target)} | {error['risk'].mean():.4f} |",
        f"| Simple rule | {cell(frame['known_1m'] >= VIOLENT, target)} "
        f"| {error['rule'].mean():.4f} |",
        "",
        f"The simple rule's error is {gain:.4f} higher (95% interval: {low:.4f} to {high:.4f}).",
        "",
        "| Predicted | Country-months | Mean predicted | Happened |",
        "|---|---|---|---|",
    ]
    for band, r in table.iterrows():
        label = f"{band.left * 100:.0f} to {band.right * 100:.0f}%"
        lines.append(f"| {label} | {r['n']:.0f} | {r['predicted']:.0%} | {r['happened']:.0%} |")
    return lines, checks


def against_baseline(frame: pd.DataFrame, warehouse: Path) -> list[str]:
    """v1's Baseline risk, marking as many countries as the score each month."""
    first, last = frame["month"].min(), frame["month"].max()
    con = duckdb.connect(str(warehouse), read_only=True)
    baseline = con.execute(
        "select country_iso3 as country, strftime(date_day, '%Y-%m') as \"month\", "
        "avg(baseline_risk) as baseline from marts.mart_country_instability "
        "where baseline_risk is not null and strftime(date_day, '%Y-%m') between ? and ? "
        "group by all",
        [first, last],
    ).df()
    con.close()
    both = frame.merge(baseline, on=["country", "month"])
    size = both.assign(m=both["risk"] >= MARKED).groupby("month")["m"].transform("sum")

    def top(name: str) -> pd.Series:
        rank = both.groupby("month")[name].rank(ascending=False, method="first")
        return rank <= size

    ours, theirs = top("risk"), top("baseline")
    violent = both["target"]
    difference = (ours.astype(int) - theirs.astype(int))[violent]
    gain, low, high = interval(both.loc[violent, "country"], difference)
    return [
        f"On the {len(both)} country-months with a Baseline risk, marking the same number:",
        "",
        "| Method | Marked that are right | Violent that are marked |",
        "|---|---|---|",
        f"| Violence risk | {cell(ours, violent)} |",
        f"| Baseline risk (v1) | {cell(theirs, violent)} |",
        "",
        f"Difference in the violent that are marked: {gain * 100:+.0f} points "
        f"(95% interval: {low * 100:+.0f} to {high * 100:+.0f}).",
    ]


def details(frame: pd.DataFrame) -> list[str]:
    marked, target = frame["risk"] >= MARKED, frame["target"]
    lines = ["| Part | Marked that are right | Violent that are marked |", "|---|---|---|"]
    for year, g in frame.groupby(frame["month"].str[:4]):
        lines.append(f"| {year} | {cell(marked[g.index], target[g.index])} |")
    quiet = frame["known_3m"] < VIOLENT
    lines += [
        "",
        f"Countries with fewer than {VIOLENT} deaths in the 3 published months: "
        f"{int((quiet & target).sum())} turned violent and {int((quiet & target & marked).sum())} "
        "of them were marked.",
    ]
    for label, wrong in {
        "Marked and not violent": marked & ~target,
        "Violent and not marked": target & ~marked,
    }.items():
        top = frame.loc[wrong, "country"].value_counts().head(8)
        names = ", ".join(f"{c} {n}" for c, n in top.items())
        lines.append(f"{label}, in months: {names}.")
    return lines


def develop(warehouse: Path) -> None:
    frame = country_months(*read(warehouse, FIT[1]), *FIT)
    formula = fit(frame, "deaths_and_fragility", TERMS)
    rate = frame.groupby(frame["known_1m"] >= VIOLENT)["target"].mean()
    saved = {
        "formula": formula.to_dict(),
        "simple_rule": [float(rate[False]), float(rate[True])],
        "fitted_on": {"months": FIT, "country_months": len(frame)},
    }
    FORMULA.write_text(json.dumps(saved, indent=2) + "\n")
    print(FORMULA.read_text())


def committed() -> str:
    """The commit of the formula. Fails if the exam's files have uncommitted changes."""

    def git(*args: str) -> str:
        done = subprocess.run(
            ["git", "-C", str(HERE), *args], check=True, capture_output=True, text=True
        )
        return done.stdout.strip()

    shared = str(HERE.parent / "index_v2" / "model.py")
    if not FORMULA.exists() or git("status", "--porcelain", "--", ".", shared):
        raise SystemExit("Commit the formula and the code of the exam before running it.")
    return git("log", "-1", "--format=%h", "--", str(FORMULA))


def test(warehouse: Path, results: Path = RESULTS) -> None:
    if results.exists():
        raise SystemExit(f"The test has already run: {results}")
    commit = committed()
    frame = country_months(*read(warehouse, TEST[1]), *TEST)
    frame = score(frame, json.loads(FORMULA.read_text()))
    baseline = against_baseline(frame, warehouse)
    lines, checks = figures(frame)
    verdict = [f"- {k}: {'yes' if ok else 'NO'}" for k, ok in checks.items()]
    verdict.append(f"- **{'PASS' if all(checks.values()) else 'FAIL'}**")
    report = [
        "# Violence risk: results",
        "",
        f"## Test, {TEST[0]} to {TEST[1]}",
        "",
        f"Formula of commit {commit}. Rules: PROTOCOL.md.",
        "",
        *verdict,
        "",
        *lines,
        "",
        "## Reported without deciding",
        "",
        *baseline,
        "",
        *details(frame),
    ]
    results.write_text("\n".join(report) + "\n")
    print(results.read_text())


def live(warehouse: Path) -> None:
    """The months of 2026, with provisional deaths. It does not decide."""
    frame = country_months(*read(warehouse, LIVE[1]), *LIVE)
    frame = score(frame, json.loads(FORMULA.read_text()))
    print("\n".join([*figures(frame)[0], "", *details(frame)]))


if __name__ == "__main__":
    commands = {"fit": develop, "test": test, "live": live}
    if len(sys.argv) != 3 or sys.argv[1] not in commands:
        raise SystemExit("Usage: exam fit|test|live WAREHOUSE")
    commands[sys.argv[1]](Path(sys.argv[2]))
