"""The violence risk formula: features, logistic regression and scores (PROTOCOL.md)."""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

from validation.backtest import FLARE_MIN_DEATHS, FLARE_RATIO, shift_month

BASELINE_DAYS = 84
RIDGE = 1.0
PUBLICATION_LAG = 2  # a day in month m sees the deaths up to the end of month m - 2
WGI_LAG = 2  # and the World Bank estimate of its year minus 2
NEWS_TERMS = ("news_level", "news_change")
TERMS = ("deaths_3m", "deaths_12m", *NEWS_TERMS, "fragility")


@dataclass(frozen=True)
class Candidate:
    share: str  # conflict | armed
    window: int  # days

    @property
    def name(self) -> str:
        return f"{self.share}_{self.window}d"


# In order of preference when the average precision is within TIE.
CANDIDATES = (
    Candidate("conflict", 7),
    Candidate("armed", 7),
    Candidate("conflict", 28),
    Candidate("armed", 28),
)
TIE = 0.01


def dense_calendar(signals: pd.DataFrame) -> pd.DataFrame:
    """One row per country and day: a quiet day counts as zero incidents."""
    days = pd.date_range(signals["event_day"].min(), signals["event_day"].max())
    index = pd.MultiIndex.from_product(
        [sorted(signals["country_iso3"].unique()), days], names=["country", "day"]
    )
    columns = ["incidents", "conflict_incidents", "armed_incidents"]
    frame = signals.rename(columns={"country_iso3": "country", "event_day": "day"})
    return frame.set_index(["country", "day"])[columns].reindex(index, fill_value=0)


def news_terms(dense: pd.DataFrame, candidate: Candidate) -> pd.DataFrame:
    """Level and change of the share of conflict incidents, as square roots."""
    grouped = dense.groupby(level="country")

    def rolling(column: str, days: int, skip: int = 0) -> pd.Series:
        return grouped[column].transform(lambda s: s.shift(skip).rolling(days).sum())

    kind = f"{candidate.share}_incidents"
    window = candidate.window
    level = np.sqrt(rolling(kind, window) / rolling("incidents", window).replace(0, np.nan))
    past = rolling(kind, BASELINE_DAYS, window) / rolling(
        "incidents", BASELINE_DAYS, window
    ).replace(0, np.nan)
    return pd.DataFrame({"news_level": level, "news_change": level - np.sqrt(past)})


def known_deaths(deaths: pd.DataFrame, month: str, months: int) -> pd.Series:
    """Deaths per country in the last ``months`` months published by ``month``."""
    first = PUBLICATION_LAG
    return deaths[[shift_month(month, -k) for k in range(first, first + months)]].sum(axis=1)


def flares(deaths: pd.DataFrame, month: str) -> pd.Series:
    """Whether each country has a flare-up in ``month`` (v1's definition)."""
    previous = deaths[[shift_month(month, -k) for k in (1, 2, 3)]].mean(axis=1)
    return (deaths[month] >= FLARE_MIN_DEATHS) & (deaths[month] >= FLARE_RATIO * previous)


def month_terms(deaths: pd.DataFrame, stability: pd.DataFrame, months: list[str]) -> pd.DataFrame:
    """Terms and target that are constant within a month, per country and month."""
    parts = []
    for month in months:
        known = stability[stability["year"] <= int(month[:4]) - WGI_LAG]
        latest = known.sort_values("year").groupby("country")["value"].last()
        part = pd.DataFrame(
            {
                "known_3m": known_deaths(deaths, month, 3),
                "known_12m": known_deaths(deaths, month, 12),
                "fragility": -latest.reindex(deaths.index),
                "target": flares(deaths, month) | flares(deaths, shift_month(month, 1)),
                "flare": flares(deaths, month),
            }
        )
        # Countries without an estimate count as the median one.
        part["fragility"] = part["fragility"].fillna(part["fragility"].median())
        part["month"] = month
        parts.append(part.rename_axis("country").reset_index())
    frame = pd.concat(parts, ignore_index=True)
    frame["deaths_3m"] = np.log1p(frame["known_3m"])
    frame["deaths_12m"] = np.log1p(frame["known_12m"])
    return frame


@dataclass(frozen=True)
class Formula:
    candidate: str
    terms: tuple[str, ...]
    intercept: float
    weights: tuple[float, ...]
    means: tuple[float, ...]
    scales: tuple[float, ...]

    def contributions(self, frame: pd.DataFrame) -> np.ndarray:
        """Log-odds each term adds against an average country."""
        x = frame[list(self.terms)].to_numpy(float)
        return (x - np.array(self.means)) / np.array(self.scales) * np.array(self.weights)

    def predict(self, frame: pd.DataFrame) -> np.ndarray:
        return 1 / (1 + np.exp(-(self.intercept + self.contributions(frame).sum(axis=1))))

    def to_dict(self) -> dict:
        return asdict(self)


def fit(frame: pd.DataFrame, candidate: str, terms: tuple[str, ...] = TERMS) -> Formula:
    """Ridge logistic regression by Newton's method, on standardized terms."""
    x = frame[list(terms)].to_numpy(float)
    y = frame["target"].to_numpy(float)
    means, scales = x.mean(axis=0), x.std(axis=0)
    design = np.column_stack([np.ones(len(x)), (x - means) / scales])
    penalty = np.diag([0.0] + [RIDGE] * len(terms))
    beta = np.zeros(design.shape[1])
    for _ in range(100):
        p = 1 / (1 + np.exp(-design @ beta))
        gradient = design.T @ (y - p) - penalty @ beta
        hessian = (design * (p * (1 - p))[:, None]).T @ design + penalty
        step = np.linalg.solve(hessian, gradient)
        beta += step
        if np.abs(step).max() < 1e-10:
            break
    else:
        raise RuntimeError("The logistic regression did not converge")
    return Formula(
        candidate,
        tuple(terms),
        float(beta[0]),
        *(tuple(map(float, v)) for v in (beta[1:], means, scales)),
    )
