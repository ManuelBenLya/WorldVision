"""Global news map: one point = one story (syndicated articles grouped)."""

from __future__ import annotations

import html
from datetime import timedelta

import numpy as np
import pandas as pd
import pydeck as pdk
import streamlit as st
from common import (
    CATEGORY_GROUP,
    GROUPS,
    INK_SECONDARY,
    NOISY_CATEGORIES,
    SEQUENTIAL_BLUE,
    data_until,
    freshness_caption,
    group_color,
    hex_to_rgba,
    load,
    manifest_mtime,
    require_data,
    split_names,
    theme_mode,
)

WINDOWS = {
    "Last hour": timedelta(hours=1),
    "6 hours": timedelta(hours=6),
    "24 hours": timedelta(hours=24),
    "3 days": timedelta(days=3),
    "7 days": timedelta(days=7),
}
# Text fields that can arrive null (NaN) from Parquet.
TEXT_FIELDS = {
    "image_url", "source_name", "category_name", "event_description", "root_description",
    "actor1_name", "actor2_name", "location_name", "persons_raw", "organizations_raw",
}  # fmt: skip
# Spiral offset (degrees) for stories sharing a coordinate, by geo precision.
SPIRAL_STEP = {"city": 0.03, "region": 0.08, "country": 0.15}
GOLDEN_ANGLE = np.pi * (3 - np.sqrt(5))
IMAGE_CSS = (
    "<style>"
    ".wv-img img{width:100%;max-height:240px;object-fit:cover;border-radius:8px}"
    ".wv-blur img{filter:blur(16px);transition:filter .2s}"
    ".wv-blur:hover img{filter:none}"
    "</style>"
)


def fmt_int(n: float) -> str:
    return f"{int(n):,}"


# --------------------------------------------------------------------------- data


require_data()
mode = theme_mode()
stories = load("map_stories")
story_events = load("map_story_events")
anchor = pd.Timestamp(data_until() or stories["last_seen"].max())

st.session_state.setdefault("selected_story", None)

# --------------------------------------------------------------------------- filters

categories = (
    stories[["category_key", "category_name"]]
    .dropna()
    .drop_duplicates()
    .assign(group=lambda d: d["category_key"].map(CATEGORY_GROUP).fillna("other"))
    .sort_values(["group", "category_name"])
)
cat_label = dict(zip(categories["category_key"], categories["category_name"], strict=True))
default_cats = [c for c in categories["category_key"] if c not in NOISY_CATEGORIES]

with st.sidebar:
    st.header("Filters")
    window_label = st.select_slider("Time window", options=list(WINDOWS), value="24 hours")
    selected_cats = st.multiselect(
        "Categories",
        options=list(categories["category_key"]),
        default=default_cats,
        format_func=lambda k: cat_label.get(k, k),
        help="Statements and verbal tension are half of all events: hidden by default.",
    )
    top_n = st.slider(
        "Maximum stories on the map",
        min_value=100,
        max_value=5000,
        value=750,
        step=50,
        help="The most important ones are shown (sources, articles and outlets).",
    )
    countries = sorted(stories["country_name"].dropna().unique())
    selected_countries = st.multiselect("Countries", countries)
    query = st.text_input("Search headlines", placeholder="e.g. ceasefire, election…")
    include_country_level = st.toggle(
        "Include stories located only at country level",
        value=False,
        help="23% of events only name the country: they would all be drawn at its centre.",
    )
    st.divider()
    view = st.radio("View", ["Stories", "Density"], horizontal=True)
    blur_images = st.toggle("Blur images", value=False, help="Useful with violent content.")
    auto_refresh = st.toggle("Auto refresh", value=True)

# --------------------------------------------------------------------------- filtering

window_start = anchor - WINDOWS[window_label]
mask = stories["last_seen"] >= window_start
mask &= stories["category_key"].isin(selected_cats)
if selected_countries:
    mask &= stories["country_name"].isin(selected_countries)
if query.strip():
    mask &= stories["title"].str.contains(query.strip(), case=False, regex=False, na=False)
if not include_country_level:
    mask &= stories["geo_precision"] != "country"

matching = stories[mask]
shown = matching.nlargest(top_n, "importance").copy()

# --------------------------------------------------------------------------- header

st.title("🌍 World events map")
st.caption(freshness_caption())

k1, k2, k3, k4 = st.columns(4)
k1.metric("Stories on the map", fmt_int(len(shown)), help=f"Of {fmt_int(len(matching))} filtered")
k2.metric("Countries", fmt_int(shown["country_iso3"].nunique()))
k3.metric("Distinct outlets", fmt_int(shown["source_name"].nunique()))
conflict_share = (
    (shown["category_key"].map(CATEGORY_GROUP) == "conflict").mean() if len(shown) else 0
)
k4.metric("Conflict stories", f"{conflict_share:.0%}")

if shown.empty:
    st.info("No story matches the filters. Widen the time window or the categories.")
    st.stop()

# --------------------------------------------------------------------------- preparation

shown["group"] = shown["category_key"].map(CATEGORY_GROUP).fillna("other")
shown["color"] = shown["group"].map(lambda g: hex_to_rgba(group_color(g, mode), 200))

# Deterministic spiral for stories sharing a coordinate (city centroids): without it only
# the top one would be clickable.
rank = shown.groupby(["lat", "lon"])["importance"].rank(method="first", ascending=False) - 1
step = shown["geo_precision"].map(SPIRAL_STEP).fillna(0.03)
radius_deg = step * np.sqrt(rank)
angle = rank * GOLDEN_ANGLE
shown["plot_lat"] = (shown["lat"] + radius_deg * np.sin(angle)).clip(-85, 85)
shown["plot_lon"] = shown["lon"] + radius_deg * np.cos(angle)

imp = shown["importance"]
spread = (imp.max() - imp.min()) or 1.0
shown["radius_px"] = 3 + 8 * (imp - imp.min()) / spread

legend_counts = shown["group"].value_counts()
legend_html = " &nbsp; ".join(
    f'<span style="white-space:nowrap"><span style="display:inline-block;width:10px;'
    f'height:10px;border-radius:50%;background:{group_color(g, mode)};margin-right:6px">'
    f"</span>{html.escape(GROUPS[g]['label'])} ({fmt_int(legend_counts.get(g, 0))})</span>"
    for g in GROUPS
    if legend_counts.get(g, 0)
)

# --------------------------------------------------------------------------- map + panel

col_map, col_panel = st.columns([3, 1.25], gap="medium")

with col_map:
    st.markdown(f"<div style='font-size:0.85rem'>{legend_html}</div>", unsafe_allow_html=True)

    surface_rgba = [25, 25, 25, 255] if mode == "dark" else [255, 255, 255, 255]
    map_cols = ["story_id", "title", "category_name", "location_name", "source_name"]
    if view == "Stories":
        layers = [
            pdk.Layer(
                "ScatterplotLayer",
                id="stories",
                data=shown[[*map_cols, "plot_lon", "plot_lat", "color", "radius_px"]],
                get_position=["plot_lon", "plot_lat"],
                get_fill_color="color",
                get_radius="radius_px",
                radius_units='"pixels"',
                stroked=True,
                get_line_color=surface_rgba,
                line_width_min_pixels=1,
                pickable=True,
                auto_highlight=True,
            )
        ]
        selected = shown[shown["story_id"] == st.session_state["selected_story"]]
        if not selected.empty:
            ink = [239, 239, 239, 255] if mode == "dark" else [25, 25, 25, 255]
            layers.append(
                pdk.Layer(
                    "ScatterplotLayer",
                    id="selected",
                    data=selected[["plot_lon", "plot_lat", "radius_px"]],
                    get_position=["plot_lon", "plot_lat"],
                    get_radius="radius_px + 5",
                    radius_units='"pixels"',
                    filled=False,
                    stroked=True,
                    get_line_color=ink,
                    line_width_min_pixels=2,
                    pickable=False,
                )
            )
        tooltip = {
            "html": "<b>{title}</b><br/>{category_name} · {location_name}<br/>"
            "<span style='opacity:.7'>{source_name}</span>",
            "style": {"maxWidth": "320px", "fontSize": "12px"},
        }
    else:
        layers = [
            pdk.Layer(
                "HeatmapLayer",
                id="density",
                data=matching[["lon", "lat", "importance"]],
                get_position=["lon", "lat"],
                get_weight="importance",
                radius_pixels=35,
                color_range=[hex_to_rgba(c)[:3] for c in SEQUENTIAL_BLUE[1:]],
            )
        ]
        tooltip = None

    deck = pdk.Deck(
        layers=layers,
        initial_view_state=pdk.ViewState(latitude=25, longitude=12, zoom=0.75),
        map_provider="carto",
        map_style="dark" if mode == "dark" else "light",
        tooltip=tooltip,
    )
    event = st.pydeck_chart(
        deck,
        on_select="rerun",
        selection_mode="single-object",
        key="map",
        height=620,
    )

    picks = ((event.selection or {}).get("objects") or {}).get("stories") or [] if event else []
    if picks and picks[0].get("story_id") != st.session_state.get("_last_map_pick"):
        st.session_state["_last_map_pick"] = picks[0]["story_id"]
        st.session_state["selected_story"] = picks[0]["story_id"]
        st.rerun()

    if view == "Density":
        st.caption("Importance-weighted density view. Switch to “Stories” to click.")
    else:
        st.caption(
            "Size = importance. Stories in the same city are spread in a spiral: "
            "positions are approximate (GDELT geolocates to the city centre)."
        )


def clean(value: object) -> str | None:
    """pandas represents text nulls as NaN (float): normalize them to None."""
    return None if value is None or (isinstance(value, float) and pd.isna(value)) else str(value)


def render_story(row: pd.Series) -> None:
    story = {k: clean(v) if k in TEXT_FIELDS else v for k, v in row.items()}
    color = group_color(CATEGORY_GROUP.get(story["category_key"], "other"), mode)
    if story["image_url"]:
        wrapper = "wv-img wv-blur" if blur_images else "wv-img"
        # No indentation: in Markdown, 4 leading spaces turn HTML into a code block.
        st.markdown(IMAGE_CSS, unsafe_allow_html=True)
        st.markdown(
            f'<div class="{wrapper}"><img src="{html.escape(story["image_url"])}" '
            'alt="Image not available" referrerpolicy="no-referrer" loading="lazy"></div>',
            unsafe_allow_html=True,
        )
        note = "Hover to see the image · " if blur_images else ""
        st.caption(f"{note}Image loaded from the original outlet.")
    else:
        st.markdown(
            f"<div style='height:110px;border-radius:8px;display:flex;align-items:center;"
            f"justify-content:center;background:{color}22;font-size:2.4rem'>📰</div>",
            unsafe_allow_html=True,
        )

    st.markdown(f"##### [{story['title']}]({story['source_url']})")
    others = int(story["n_outlets"]) - 1
    outlets = f"**{story['source_name']}**" + (f" and {others} more outlets" if others > 0 else "")
    st.markdown(
        f"<span style='display:inline-block;width:10px;height:10px;border-radius:50%;"
        f"background:{color};margin-right:6px'></span>"
        f"{html.escape(story['category_name'] or 'Uncategorized')}"
        f" · {outlets}",
        unsafe_allow_html=True,
    )

    m1, m2, m3 = st.columns(3)
    m1.metric("Importance", f"{story['importance']:.1f}")
    m2.metric("Sources", fmt_int(story["num_sources"]))
    m3.metric("Tone", f"{story['tone']:+.1f}" if pd.notna(story["tone"]) else "—")

    actors = " → ".join(a for a in (story["actor1_name"], story["actor2_name"]) if a)
    precision = {"city": "city", "region": "region", "country": "country only"}.get(
        story["geo_precision"], "—"
    )
    lines = [
        f"**What:** {story['event_description'] or story['event_code']}"
        + (f" ({story['root_description'].capitalize()})" if story["root_description"] else ""),
        f"**Actors:** {actors.title()}" if actors else None,
        f"**Where:** {story['location_name'] or '—'} · precision: {precision}",
        f"**First seen:** {story['first_seen']:%d %b %H:%M} UTC",
    ]
    persons = split_names(story["persons_raw"])
    if persons:
        lines.append(f"**People:** {', '.join(persons)}")
    orgs = split_names(story["organizations_raw"])
    if orgs:
        lines.append(f"**Organizations:** {', '.join(orgs)}")
    st.markdown("  \n".join(line for line in lines if line))

    evs = story_events[story_events["story_id"] == story["story_id"]]
    with st.expander(f"Extracted CAMEO events ({len(evs)})"):
        st.dataframe(
            evs[
                ["event_description", "actor1_name", "actor2_name", "location_name", "num_sources"]
            ],
            hide_index=True,
            column_config={
                "event_description": "Event",
                "actor1_name": "Actor 1",
                "actor2_name": "Actor 2",
                "location_name": "Location",
                "num_sources": st.column_config.NumberColumn("Sources", format="%d"),
            },
        )
    st.link_button("Read the story at the source ↗", story["source_url"], width="stretch")


with col_panel:
    current = stories[stories["story_id"] == st.session_state["selected_story"]]
    if not current.empty:
        render_story(current.iloc[0])
        if st.button("Close", width="stretch"):
            st.session_state["selected_story"] = None
            st.rerun()
    else:
        st.markdown("##### Click a point on the map")
        st.caption("Or start with the top stories of the window:")
        for _, row in shown.head(6).iterrows():
            label = row["title"] if len(row["title"]) <= 90 else row["title"][:87] + "…"
            if st.button(label, key=f"top-{row['story_id']}", width="stretch"):
                st.session_state["selected_story"] = row["story_id"]
                st.rerun()

# --------------------------------------------------------------------------- table

with st.expander(f"Table of the {fmt_int(len(shown))} stories on the map"):
    table = st.dataframe(
        shown[
            ["title", "category_name", "location_name", "source_name", "n_outlets", "importance"]
        ],
        hide_index=True,
        on_select="rerun",
        selection_mode="single-row",
        key="table",
        column_config={
            "title": st.column_config.TextColumn("Headline", width="large"),
            "category_name": "Category",
            "location_name": "Location",
            "source_name": "Outlet",
            "n_outlets": st.column_config.NumberColumn("Outlets", format="%d"),
            "importance": st.column_config.ProgressColumn(
                "Importance",
                min_value=0.0,
                max_value=float(shown["importance"].max()),
                format="%.1f",
            ),
        },
    )
    rows = table.selection.rows if table else []
    if rows:
        picked = shown.iloc[rows[0]]["story_id"]
        if picked != st.session_state.get("_last_table_pick"):
            st.session_state["_last_table_pick"] = picked
            st.session_state["selected_story"] = picked
            st.rerun()

# --------------------------------------------------------------------------- refresh

st.session_state["_seen_manifest"] = manifest_mtime()

if auto_refresh:

    @st.fragment(run_every="60s")
    def _watch_for_new_data() -> None:
        # Reload the whole page when the pipeline publishes a new export.
        if manifest_mtime() > st.session_state.get("_seen_manifest", 0):
            st.rerun(scope="app")

    _watch_for_new_data()

st.caption(
    f"<span style='color:{INK_SECONDARY[mode]}'>Window: {window_label.lower()} up to "
    f"{anchor:%d %b %H:%M} UTC.</span>",
    unsafe_allow_html=True,
)
