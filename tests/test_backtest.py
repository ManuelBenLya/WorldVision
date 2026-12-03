import numpy as np
import pandas as pd

from validation import backtest


def test_kendall_tau_handles_agreement_reversal_and_ties():
    a = np.array([1.0, 2.0, 3.0, 4.0])
    assert backtest.kendall_tau(a, a) == 1
    assert backtest.kendall_tau(a, -a) == -1
    assert round(backtest.kendall_tau(a, np.array([1.0, 1.0, 2.0, 3.0])), 3) == 0.913


def test_flare_up_needs_minimum_deaths_and_doubling():
    columns = backtest.months("2025-11", backtest.LAST_MONTH)
    deaths = pd.DataFrame(0, index=["JUMP", "SMALL", "STEADY"], columns=columns)
    deaths.loc["JUMP", "2026-05"] = 40
    deaths.loc["SMALL", "2026-05"] = 24
    deaths.loc["STEADY", :] = 100

    flares = backtest.flare_ups(deaths)

    assert list(zip(flares["country"], flares["month"], strict=True)) == [("JUMP", "2026-05")]


def test_instability_ranks_deaths_under_the_minimum_as_none():
    day = pd.DataFrame(
        {
            "escalation_score": [0.0, 0.0, 0.0],
            "fatalities_365d": [0, 4, 100],
            "fatalities_per_100k": [0.0, 0.1, 5.0],
            "political_stability": [0.0, 0.0, 0.0],
        }
    )
    scores = backtest.instability(day, 0.5, 0.6, 25)
    assert scores[0] == scores[1] < scores[2]
