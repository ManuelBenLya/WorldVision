"""Analytics dashboard: activity per country and trend over time."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from common import (
    DIVERGING_RED_BLUE,
    GROUPS,
    SEQUENTIAL_BLUE,
    WORLD_VIEW,
    data_until,
    freshness_caption,
    group_color,
    load,
    require_data,
    theme_mode,
)
from plotly.subplots import make_subplots

# Ratio metrics only for countries with enough volume (otherwise it is noise).
MIN_EVENTS_FOR_SHARES = 200

METRICS = {
    "protest_events": ("Protest events", "sequential", "{:,.0f}"),
    "armed_violence_events": ("Armed violence events", "sequential", "{:,.0f}"),
    "protests_per_1000": ("Protests per 1,000 events", "sequential", "{:.1f}"),
    "conflict_share_pct": ("Conflict share (%)", "sequential", "{:.1f}"),
    "weighted_avg_tone": ("Average coverage tone", "diverging", "{:+.2f}"),
}
SHARE_METRICS = {"protests_per_1000", "conflict_share_pct", "weighted_avg_tone"}


def fmt_int(n: float) -> str:
    return f"{int(n):,}"


require_data()
mode = theme_mode()
daily = load("country_daily")
countries = load("countries")
daily = daily.merge(
    countries[["country_iso3", "country_name", "continent_name"]], on="country_iso3", how="left"
)
daily["event_day"] = pd.to_datetime(daily["event_day"])

# The last day is incomplete unless the data reaches the end of that day.
until = data_until()
last_day = daily["event_day"].max()
if until is not None and until.hour < 23:
    last_complete = last_day - pd.Timedelta(days=1)
else:
    last_complete = last_day

st.title("📊 Dashboard")
st.caption(freshness_caption())

# --------------------------------------------------------------------------- filters (one row)

f1, f2, f3 = st.columns([1, 2, 2])
period_days = f1.selectbox("Period", [7, 30, 90], index=1, format_func=lambda d: f"{d} days")
continents = sorted(daily["continent_name"].dropna().unique())
sel_continents = f2.multiselect("Continents", continents, placeholder="All")
metric = f3.selectbox("Metric", list(METRICS), format_func=lambda m: METRICS[m][0])

end = last_complete
start = end - pd.Timedelta(days=period_days - 1)
prev_start, prev_end = start - pd.Timedelta(days=period_days), start - pd.Timedelta(days=1)
available_days = (end - daily["event_day"].min()).days + 1
if available_days < period_days:
    st.info(
        f"Only {available_days} complete days of data: extend the history with "
        "`make backfill DAYS=90`."
    )

scope = daily if not sel_continents else daily[daily["continent_name"].isin(sel_continents)]
current = scope[scope["event_day"].between(start, end)]
previous = scope[scope["event_day"].between(prev_start, prev_end)]

# --------------------------------------------------------------------------- KPIs


def kpi(col, label: str, field: str) -> None:
    now, before = current[field].sum(), previous[field].sum()
    delta = f"{(now - before) / before:+.0%} vs previous period" if before else None
    col.metric(label, fmt_int(now), delta=delta, delta_color="off")


c1, c2, c3, c4 = st.columns(4)
kpi(c1, "Events", "total_events")
kpi(c2, "Protests", "protest_events")
kpi(c3, "Armed violence", "armed_violence_events")
kpi(c4, "Formal agreements signed", "formal_agreement_events")

# --------------------------------------------------------------------------- country aggregates

by_country = current.groupby(["country_iso3", "country_name"], as_index=False).agg(
    total_events=("total_events", "sum"),
    total_articles=("total_articles", "sum"),
    protest_events=("protest_events", "sum"),
    armed_violence_events=("armed_violence_events", "sum"),
    conflict_events=("conflict_events", "sum"),
)
# Daily tone is already article-weighted: re-weight it to aggregate over the period.
tone = (
    current.assign(w=current["weighted_avg_tone"] * current["total_articles"])
    .groupby("country_iso3")[["w", "total_articles"]]
    .sum()
)
by_country["weighted_avg_tone"] = by_country["country_iso3"].map(
    tone["w"] / tone["total_articles"].where(tone["total_articles"] > 0)
)
by_country["protests_per_1000"] = 1000 * by_country["protest_events"] / by_country["total_events"]
by_country["conflict_share_pct"] = 100 * by_country["conflict_events"] / by_country["total_events"]
if metric in SHARE_METRICS:
    plotted = by_country[by_country["total_events"] >= MIN_EVENTS_FOR_SHARES]
else:
    plotted = by_country

label, scale_kind, value_fmt = METRICS[metric]

# --------------------------------------------------------------------------- choropleth map

st.subheader(label)
if scale_kind == "diverging":
    lo, mid, hi = DIVERGING_RED_BLUE[mode]
    limit = float(plotted[metric].abs().quantile(0.95) or 1)
    choropleth_kwargs = {
        "color_continuous_scale": [lo, mid, hi],
        "range_color": (-limit, limit),
        "color_continuous_midpoint": 0,
    }
else:
    choropleth_kwargs = {"color_continuous_scale": SEQUENTIAL_BLUE}

fig_map = px.choropleth(
    plotted[plotted["country_iso3"] != "ATA"],
    locations="country_iso3",
    color=metric,
    hover_name="country_name",
    hover_data={"country_iso3": False, metric: ":.1f", "total_events": ":,"},
    labels={metric: label, "total_events": "Events"},
    **choropleth_kwargs,
)
surface = "#191919" if mode == "dark" else "#ffffff"
fig_map.update_traces(marker_line_color=surface, marker_line_width=0.6)  # separation = surface
fig_map.update_geos(
    **WORLD_VIEW,
    showframe=False,
    showcoastlines=False,
    projection_type="natural earth",
    bgcolor="rgba(0,0,0,0)",
    showcountries=False,
    showland=True,
    landcolor="#383838" if mode == "dark" else "#efefef",  # countries without data
)
fig_map.update_layout(
    height=430,
    margin={"l": 0, "r": 0, "t": 0, "b": 0},
    coloraxis_colorbar={"title": "", "thickness": 10},
)
st.plotly_chart(fig_map, width="stretch")
if metric in SHARE_METRICS:
    st.caption(
        f"Only countries with at least {MIN_EVENTS_FOR_SHARES} events in the period. "
        "Absolute counts favour countries with more English-language media coverage."
    )

# --------------------------------------------------------------------------- ranking + series

left, right = st.columns([1, 1.4], gap="large")

with left:
    st.subheader("Top 15 countries")
    top = plotted.nlargest(15, metric).sort_values(metric)
    fig_bar = go.Figure(
        go.Bar(
            x=top[metric],
            y=top["country_name"],
            orientation="h",
            marker={"color": SEQUENTIAL_BLUE[4] if mode == "light" else SEQUENTIAL_BLUE[3]},
            hovertemplate="%{y}: %{x:.1f}<extra></extra>",
        )
    )
    fig_bar.update_layout(
        barcornerradius=4,
        height=470,
        margin={"l": 0, "r": 10, "t": 10, "b": 0},
        xaxis={"title": label, "showgrid": True, "zeroline": False},
        yaxis={"title": ""},
        bargap=0.25,
    )
    st.plotly_chart(fig_bar, width="stretch")

with right:
    st.subheader("Daily trend")
    country_options = ["Global", *sorted(by_country["country_name"].dropna().unique())]
    series_scope = st.selectbox("Scope", country_options, label_visibility="collapsed")
    series_src = scope if series_scope == "Global" else scope[scope["country_name"] == series_scope]
    series_src = series_src[series_src["event_day"].between(start, end)]
    series = (
        series_src.assign(
            conflict=lambda d: (
                d["armed_violence_events"] + d["coercion_events"] + d["threat_events"]
            ),
            protest=lambda d: d["protest_events"],
            cooperation=lambda d: d["diplomacy_events"] + d["cooperation_events"],
        )
        .groupby("event_day")[["conflict", "protest", "cooperation"]]
        .sum()
        .reset_index()
    )
    # Small multiples: the three series differ by two orders of magnitude
    # (protests ≈ 1% of cooperation). On a shared axis protests would be a flat line, and
    # dual Y axes confuse. One panel per group, each with its own axis.
    groups = ("conflict", "protest", "cooperation")
    fig_line = make_subplots(
        rows=3,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.09,
        subplot_titles=[GROUPS[g]["label"] for g in groups],
    )
    for i, group in enumerate(groups, start=1):
        fig_line.add_trace(
            go.Scatter(
                x=series["event_day"],
                y=series[group],
                name=GROUPS[group]["label"],
                mode="lines",
                line={"width": 2, "color": group_color(group, mode)},
                hovertemplate="%{x|%d %b}: %{y:,.0f} events<extra></extra>",
                showlegend=False,
            ),
            row=i,
            col=1,
        )
        fig_line.update_yaxes(rangemode="tozero", nticks=4, row=i, col=1)
    fig_line.update_annotations(font_size=12, x=0, xanchor="left")
    fig_line.update_layout(height=470, margin={"l": 0, "r": 10, "t": 25, "b": 0})
    st.plotly_chart(fig_line, width="stretch")
    st.caption(
        "Events per publication day (UTC); each panel has its own scale. "
        "The current, incomplete day is omitted."
    )

# --------------------------------------------------------------------------- table

with st.expander("Table by country"):
    st.dataframe(
        by_country.sort_values("total_events", ascending=False)[
            [
                "country_name",
                "total_events",
                "protest_events",
                "armed_violence_events",
                "protests_per_1000",
                "conflict_share_pct",
                "weighted_avg_tone",
            ]
        ],
        hide_index=True,
        column_config={
            "country_name": "Country",
            "total_events": st.column_config.NumberColumn("Events", format="%d"),
            "protest_events": st.column_config.NumberColumn("Protests", format="%d"),
            "armed_violence_events": st.column_config.NumberColumn("Armed violence", format="%d"),
            "protests_per_1000": st.column_config.NumberColumn("Protests/1,000", format="%.1f"),
            "conflict_share_pct": st.column_config.NumberColumn("Conflict %", format="%.1f"),
            "weighted_avg_tone": st.column_config.NumberColumn("Tone", format="%+.2f"),
        },
    )
