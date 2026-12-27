import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

from validation.backtest import months
from validation.violence_risk import exam


def deaths(*rows: tuple[str, str, int]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["country", "month", "deaths"])


STABILITY = pd.DataFrame(
    {
        "country": ["AAA", "BBB", "AAA", "AAA"],
        "year": [2021, 2021, 2022, 2023],
        "value": [-1.0, 1.0, -2.0, -9.0],
    }
)


def test_target_is_25_deaths_this_month_or_the_next():
    frame = exam.country_months(
        deaths(("AAA", "2024-06", 25), ("BBB", "2024-06", 24)), STABILITY, "2024-04", "2024-07"
    )
    target = frame.set_index(["country", "month"])["target"]
    assert target["AAA"].tolist() == [False, True, True, False]
    assert not target["BBB"].any()


def test_terms_only_use_what_was_published():
    before = deaths(("AAA", "2023-05", 7), ("AAA", "2024-02", 40), ("AAA", "2024-04", 2))
    # What a day of June 2024 cannot know: May, June and July.
    after = pd.concat(
        [before, deaths(("AAA", "2024-05", 900), ("AAA", "2024-06", 900), ("AAA", "2024-07", 900))]
    )
    columns = ["known_1m", "known_3m", *exam.TERMS]
    one, two = (
        exam.country_months(d, STABILITY, "2024-06", "2024-06").set_index("country").loc["AAA"]
        for d in (before, after)
    )
    assert one[columns].tolist() == two[columns].tolist()
    assert (one["known_1m"], one["known_3m"]) == (2, 42)
    assert np.expm1(one["deaths_12m"]) == pytest.approx(49)
    assert one["fragility"] == 2.0  # 2022's estimate, not 2023's


def test_a_month_without_deaths_after_the_period_stops_the_exam(tmp_path):
    import duckdb

    path = tmp_path / "w.duckdb"
    con = duckdb.connect(str(path))
    con.execute("create schema staging")
    con.execute(
        "create table staging.stg_ucdp__events as select 'AAA' as country_iso3, "
        "date '2025-12-03' as date_start, date '2025-12-04' as date_end, 5 as fatalities_best"
    )
    con.execute(
        "create table staging.stg_worldbank__indicators as select 'AAA' as country_iso3, "
        "2023 as year, 1.0 as value, 'GOV_WGI_PV.EST' as indicator_id"
    )
    con.close()
    with pytest.raises(SystemExit, match="2026-01"):
        exam.read(path, "2025-12")
    assert exam.read(path, "2025-11")[0]["deaths"].tolist() == [5]


def perfect(n: int = 200) -> pd.DataFrame:
    target = np.arange(n) % 4 == 0
    return pd.DataFrame(
        {
            "country": [f"C{i % 20:02d}" for i in range(n)],
            "month": "2024-01",
            "target": target,
            "risk": np.where(target, 0.97, 0.02),
            "rule": np.where(target, 0.7, 0.2),
            "known_1m": 0,
            "known_3m": 0,
        }
    )


def test_the_criterion_passes_and_fails_for_the_right_reason():
    good = perfect()
    assert list(exam.figures(good)[1].values()) == [True, True, True, True]

    overconfident = good.assign(risk=np.where(good["target"], 0.97, 0.45))
    assert list(exam.figures(overconfident)[1].values()) == [True, True, False, False]

    timid = good.assign(risk=np.where(good["target"] & (good.index % 8 == 0), 0.97, 0.02))
    right, detected, *_ = exam.figures(timid)[1].values()
    assert (right, detected) == (True, False)

    worse = good.assign(rule=good["risk"], risk=good["rule"])
    assert not list(exam.figures(worse)[1].values())[3]


def test_the_test_runs_only_once(tmp_path):
    results = tmp_path / "RESULTS.md"
    results.write_text("done")
    with pytest.raises(SystemExit, match="already run"):
        exam.test(tmp_path / "no.duckdb", results)


def test_the_fit_stops_before_the_test():
    assert exam.shift_month(exam.FIT[1], 1) < exam.TEST[0]
    assert len(months(*exam.TEST)) == 24


def test_the_saved_formula_is_read_back(tmp_path):
    frame = exam.country_months(
        deaths(*(("AAA", m, 60) for m in months("2022-01", "2024-08"))),
        STABILITY,
        "2024-01",
        "2024-06",
    )
    formula = exam.fit(frame, "x", exam.TERMS)
    saved = json.loads(json.dumps({"formula": formula.to_dict(), "simple_rule": [0.1, 0.9]}))
    scored = exam.score(frame, saved)
    assert scored["risk"].tolist() == formula.predict(frame).tolist()
    assert scored.groupby("country")["rule"].first().to_dict() == {"AAA": 0.9, "BBB": 0.1}


def test_the_app_uses_the_formula_that_passed_the_test():
    project = Path(__file__).parents[1] / "transform" / "dbt_project.yml"
    var = yaml.safe_load(project.read_text())["vars"]
    formula = json.loads(exam.FORMULA.read_text())["formula"]
    weights = dict(zip(formula["terms"], formula["weights"], strict=True))
    scales = dict(zip(formula["terms"], formula["scales"], strict=True))
    raw = {term: weights[term] / scales[term] for term in formula["terms"]}
    means = dict(zip(formula["terms"], formula["means"], strict=True))
    intercept = formula["intercept"] - sum(raw[t] * means[t] for t in raw)
    assert var["risk_intercept"] == pytest.approx(intercept, abs=5e-5)
    assert var["risk_weight_deaths_3m"] == pytest.approx(raw["deaths_3m"], abs=5e-5)
    assert var["risk_weight_deaths_12m"] == pytest.approx(raw["deaths_12m"], abs=5e-5)
    # Fragility is minus the World Bank's stability.
    assert var["risk_weight_stability"] == pytest.approx(raw["fragility"], abs=5e-5)
