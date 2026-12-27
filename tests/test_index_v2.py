import numpy as np
import pandas as pd
import pytest

from validation.backtest import months
from validation.index_v2 import exam, model


def deaths_table(**rows: dict[str, int]) -> pd.DataFrame:
    table = pd.DataFrame(0, index=sorted(rows), columns=months("2022-01", "2024-12"))
    for country, values in rows.items():
        for month, value in values.items():
            table.loc[country, month] = value
    return table


def test_known_deaths_leave_out_the_months_ucdp_has_not_published():
    deaths = deaths_table(AAA={"2024-06": 1000, "2024-05": 500, "2024-04": 7, "2024-02": 3})
    assert model.known_deaths(deaths, "2024-06", 3)["AAA"] == 10
    assert model.known_deaths(deaths, "2024-06", 2)["AAA"] == 7


def test_target_is_a_flare_up_this_month_or_the_next():
    deaths = deaths_table(AAA={"2024-06": 40}, BBB={"2024-06": 24})
    stability = pd.DataFrame({"country": ["AAA"], "year": [2022], "value": [-1.0]})
    terms = model.month_terms(deaths, stability, months("2024-04", "2024-07"))
    by = terms.set_index(["country", "month"])
    assert by.loc["AAA", "target"].to_dict() == {
        "2024-04": False,
        "2024-05": True,
        "2024-06": True,
        "2024-07": False,
    }
    assert not by.loc["BBB", "target"].any()


def test_fragility_ignores_estimates_not_published_yet():
    deaths = deaths_table(AAA={})
    stability = pd.DataFrame({"country": ["AAA"] * 2, "year": [2022, 2023], "value": [-1.0, -2.0]})
    terms = model.month_terms(deaths, stability, ["2024-11"])
    assert terms["fragility"].tolist() == [1.0]


@pytest.mark.parametrize("candidate", model.CANDIDATES, ids=lambda c: c.name)
def test_news_terms_do_not_see_the_future(candidate):
    rng = np.random.default_rng(1)
    days = pd.date_range("2024-01-01", periods=200)
    signals = pd.DataFrame(
        {
            "country_iso3": "AAA",
            "event_day": days,
            "incidents": 100,
            "conflict_incidents": rng.integers(5, 30, 200),
            "armed_incidents": rng.integers(1, 5, 200),
        }
    )
    changed = signals.copy()
    changed.loc[150:, ["conflict_incidents", "armed_incidents"]] = 99
    before = model.news_terms(model.dense_calendar(signals), candidate).iloc[:150]
    after = model.news_terms(model.dense_calendar(changed), candidate).iloc[:150]
    pd.testing.assert_frame_equal(before, after)

    # The level is the share of the window; the change compares it with the 84 days before.
    share = signals[f"{candidate.share}_incidents"] / 100
    last, window = 149, candidate.window
    level = np.sqrt(share[last - window + 1 : last + 1].mean())
    past = np.sqrt(share[last - window - 83 : last - window + 1].mean())
    assert after["news_level"].iloc[last] == pytest.approx(level)
    assert after["news_change"].iloc[last] == pytest.approx(level - past)


def test_fit_recovers_the_weights_of_a_known_formula():
    rng = np.random.default_rng(2)
    x = rng.normal(size=(40_000, 2)) * [2.0, 0.5] + [1.0, -3.0]
    odds = -1 + 0.8 * (x[:, 0] - 1) / 2 - 0.5 * (x[:, 1] + 3) / 0.5
    frame = pd.DataFrame(x, columns=["a", "b"])
    frame["target"] = rng.random(len(x)) < 1 / (1 + np.exp(-odds))
    formula = model.fit(frame, "x", ("a", "b"))
    assert formula.weights == pytest.approx((0.8, -0.5), abs=0.05)
    assert formula.predict(frame).mean() == pytest.approx(frame["target"].mean(), abs=1e-3)
    assert exam.read_formula(formula.to_dict()) == formula


def test_alerts_and_detections():
    countries = [f"C{i:02d}" for i in range(11)]
    rows = [(c, m) for m in ("2024-01", "2024-02") for c in countries]
    monthly = pd.DataFrame(rows, columns=["country", "month"])
    monthly["score"] = 0.0
    monthly["flare"] = monthly["target"] = False
    at = monthly.set_index(["country", "month"]).index
    monthly.loc[at.get_loc(("C05", "2024-01")), "score"] = 1.0
    monthly.loc[at.get_loc(("C05", "2024-01")), "target"] = True
    monthly.loc[at.get_loc(("C05", "2024-02")), ["flare", "target"]] = True
    monthly.loc[at.get_loc(("C09", "2024-02")), ["flare", "target"]] = True

    # 10% of 11 countries, rounded up, whatever the ties.
    assert exam.alerts(monthly, "score").groupby(monthly["month"]).sum().tolist() == [2, 2]
    events, alerted = exam.detections(monthly, "score")
    # C05 was alerted the month before; C09 never.
    assert dict(zip(events["country"], events["hit"], strict=True)) == {"C05": True, "C09": False}
    assert alerted["hit"].sum() == 1


def test_the_interval_of_a_method_against_itself_is_zero():
    monthly = pd.DataFrame(
        {
            "country": ["A", "B", "C"],
            "month": "2024-01",
            "score": [3.0, 2.0, 1.0],
            "flare": True,
            "target": True,
        }
    )
    assert exam.difference_interval(monthly, "score", "score") == (0, 0, 0)


def test_the_test_runs_only_once(tmp_path):
    report = tmp_path / "report.md"
    report.write_text("done")
    with pytest.raises(SystemExit, match="already run"):
        exam.test(tmp_path / "no.duckdb", report)


def test_the_history_covers_the_longest_window_of_the_first_day():
    longest = max(c.window for c in model.CANDIDATES) + model.BASELINE_DAYS
    first_scored = pd.Timestamp(f"{exam.DEVELOPMENT[0]}-01")
    assert (first_scored - pd.Timestamp(exam.FIRST_SIGNALS)).days + 1 >= longest


def test_a_missing_term_stops_the_exam_before_any_result():
    frame = pd.DataFrame({"country": ["AAA", "BBB"], "conflict_28d:news_change": [0.1, None]})
    with pytest.raises(SystemExit, match="conflict_28d:news_change"):
        exam.require_complete(frame)
    exam.require_complete(frame.head(1))
