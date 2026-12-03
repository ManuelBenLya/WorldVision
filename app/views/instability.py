"""Country instability index: whose news is unusual this week, and why.

Scores come from ``mart_country_instability`` (docs/index-methodology.md). Each row
summarizes the 7 days ending on its day, so "this week" is the latest day.
"""

from __future__ import annotations

import html

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from common import SEQUENTIAL_BLUE, WORLD_VIEW, freshness_caption, load, require_data, theme_mode

SCORES = {
    "escalation_score": "Escalation (this week vs the country's own normal)",
    "instability_score": "Instability (escalation and baseline risk)",
    "baseline_risk": "Baseline risk (structural)",
}
PILLARS = {
    "conflict_pillar": "Conflict",
    "protest_pillar": "Protests",
    "sentiment_pillar": "Sentiment",
}
# Map story categories that explain each pillar.
DRIVER_CATEGORIES = {"conflict": ("armed_violence", "coercion"), "protest": ("protest",)}
TOP_N = 15

require_data()
mode = theme_mode()
bar_color = SEQUENTIAL_BLUE[4] if mode == "light" else SEQUENTIAL_BLUE[3]
index = load("country_instability")
countries = load("countries")[["country_iso3", "country_name"]]
index = index.merge(countries, on="country_iso3", how="left")
index["date_day"] = pd.to_datetime(index["date_day"])
latest_day = index["date_day"].max()
latest = index[index["date_day"] == latest_day]
ranked = latest.dropna(subset=["escalation_score"]).sort_values("escalation_score", ascending=False)

st.title("📈 Instability index")
st.caption(freshness_caption())
st.info(
    "Experimental (v1). Escalation measures how unusual a country's news is this week; it "
    "is not a reliable sign of rising violence: in the backtest against UCDP, the weekly "
    "top 10 did no better than chance (docs/index-methodology.md). It is not a forecast. "
    "Baseline risk combines UCDP fatalities (about a month behind) and World Bank political "
    "stability. Sources: GDELT, UCDP and World Bank (CC BY 4.0)."
)

if ranked.empty:
    st.warning(
        "No country has a score yet: the index needs at least 9 weeks of event history "
        "(`make backfill DAYS=365`)."
    )
    st.stop()


def horizontal_bars(values: pd.Series, labels: pd.Series, height: int, title: str) -> go.Figure:
    fig = go.Figure(
        go.Bar(
            x=values,
            y=labels,
            orientation="h",
            marker={"color": bar_color},
            text=[f"{v:.0f}" for v in values],
            textposition="outside",
            cliponaxis=False,
            hovertemplate="%{y}: %{x:.1f}<extra></extra>",
        )
    )
    fig.update_layout(
        barcornerradius=4,
        height=height,
        margin={"l": 0, "r": 30, "t": 10, "b": 0},
        xaxis={"title": title, "range": [0, 100], "zeroline": False},
        yaxis={"title": "", "autorange": "reversed"},
        bargap=0.25,
    )
    return fig


# --------------------------------------------------------------------------- ranking + map

left, right = st.columns([1, 1.4], gap="large")

with left:
    st.subheader("Unusual this week")
    top = ranked.head(TOP_N)
    st.plotly_chart(
        horizontal_bars(top["escalation_score"], top["country_name"], 470, "Escalation (0-100)"),
        width="stretch",
    )

with right:
    score = st.selectbox("Map", list(SCORES), format_func=SCORES.get, label_visibility="collapsed")
    fig_map = px.choropleth(
        latest.dropna(subset=[score]),
        locations="country_iso3",
        color=score,
        range_color=(0, 100),
        color_continuous_scale=SEQUENTIAL_BLUE,
        hover_name="country_name",
        hover_data={"country_iso3": False, score: ":.0f"},
        labels={score: "Score"},
    )
    fig_map.update_traces(
        marker_line_color="#191919" if mode == "dark" else "#ffffff", marker_line_width=0.6
    )
    fig_map.update_geos(
        **WORLD_VIEW,
        showframe=False,
        showcoastlines=False,
        projection_type="natural earth",
        bgcolor="rgba(0,0,0,0)",
        showcountries=False,
        showland=True,
        landcolor="#383838" if mode == "dark" else "#efefef",
    )
    fig_map.update_layout(
        height=420,
        margin={"l": 0, "r": 0, "t": 0, "b": 0},
        coloraxis_colorbar={"title": "", "thickness": 10},
    )
    st.plotly_chart(fig_map, width="stretch")
    st.caption(
        f"{len(ranked)} countries have enough news volume for an escalation score. "
        "Grey means no score, not stability."
    )

# --------------------------------------------------------------------------- one country

st.divider()
names = ranked["country_name"].dropna().tolist()
name = st.selectbox("Why? Pick a country", names)
row = ranked[ranked["country_name"] == name].iloc[0]


def fmt_score(value: float) -> str:
    return "—" if pd.isna(value) else f"{value:.0f}"


m1, m2, m3 = st.columns(3)
m1.metric("Escalation", fmt_score(row["escalation_score"]))
m2.metric("Baseline risk", fmt_score(row["baseline_risk"]))
delta = row["score_delta"]
m3.metric(
    "Instability",
    fmt_score(row["instability_score"]),
    delta=None if pd.isna(delta) else f"{delta:+.0f} vs 7 days earlier",
    delta_color="inverse",
)

if not pd.isna(row["fatalities_365d"]):
    st.caption(f"UCDP fatalities in the past 12 months: {int(row['fatalities_365d']):,}")

pillar_col, trend_col = st.columns([1, 1.4], gap="large")
with pillar_col:
    st.markdown("##### Pillars")
    st.plotly_chart(
        horizontal_bars(
            pd.Series([row[p] for p in PILLARS]),
            pd.Series(list(PILLARS.values())),
            230,
            "0 = a normal week",
        ),
        width="stretch",
    )
with trend_col:
    st.markdown("##### Escalation over time")
    history = index[index["country_name"] == name].sort_values("date_day")
    fig_line = go.Figure(
        go.Scatter(
            x=history["date_day"],
            y=history["escalation_score"],
            mode="lines",
            line={"width": 2, "color": bar_color},
            hovertemplate="7 days to %{x|%d %b %Y}: %{y:.0f}<extra></extra>",
        )
    )
    fig_line.update_layout(
        height=230,
        margin={"l": 0, "r": 10, "t": 10, "b": 0},
        yaxis={"range": [0, 100]},
    )
    st.plotly_chart(fig_line, width="stretch")

# --------------------------------------------------------------------------- stories behind it

st.markdown("##### Top stories of the week")
stories = load("map_stories")
mine = stories[
    (stories["country_iso3"] == row["country_iso3"])
    & (stories["last_seen"] >= stories["last_seen"].max() - pd.Timedelta(days=7))
]
categories = DRIVER_CATEGORIES.get(row["top_driver"])
if categories:
    st.caption(f"Main driver: {row['top_driver']}. Stories of that kind, most covered first.")
    mine = mine[mine["category_key"].isin(categories)]
else:
    st.caption("Most covered stories of any kind.")

top_stories = mine.nlargest(3, "importance")
if top_stories.empty:
    st.write("No matching story in the map window.")
for story in top_stories.itertuples():
    # Headlines and URLs come from third-party pages: escape them and allow only http(s).
    title = html.escape(html.unescape(str(story.title)))
    url = str(story.source_url)
    if url.startswith(("http://", "https://")):
        title = f'<a href="{html.escape(url)}" target="_blank" rel="noreferrer">{title}</a>'
    source = html.escape(str(story.source_name))
    st.markdown(f"<p>{title}<br><small>{source}</small></p>", unsafe_allow_html=True)

with st.expander("Table of all scored countries"):
    columns = ["country_name", *SCORES, *PILLARS, "incidents_7d"]
    st.dataframe(
        ranked[columns],
        hide_index=True,
        column_config={
            "country_name": "Country",
            "escalation_score": st.column_config.NumberColumn("Escalation", format="%.0f"),
            "instability_score": st.column_config.NumberColumn("Instability", format="%.0f"),
            "baseline_risk": st.column_config.NumberColumn("Baseline risk", format="%.0f"),
            **{
                key: st.column_config.NumberColumn(label, format="%.0f")
                for key, label in PILLARS.items()
            },
            "incidents_7d": st.column_config.NumberColumn("Incidents (7 days)", format="%d"),
        },
    )
