"""Build the dbt reference seeds from public sources.

* GeoNames ``countryInfo.txt`` (CC BY 4.0): ISO-2, ISO-3 and **FIPS 10-4** per country.
  GDELT geolocates with FIPS codes, so this table bridges FIPS → ISO-3.
* CAMEO code table published by GDELT.
* Natural Earth 1:10m countries (public domain): each country's label point, inside its
  main landmass, where the map puts a story placed in the whole country.
* Natural Earth 1:10m states and provinces (public domain): each first-level region's
  names and label point, where the map puts a story whose headline names only the region.

The resulting CSVs are versioned in ``transform/seeds`` so the pipeline is reproducible
offline; this module is only needed to refresh them.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

import requests

from ingestion.http import build_session

GEONAMES_URL = "https://download.geonames.org/export/dump/countryInfo.txt"
CAMEO_EVENTCODES_URL = "https://www.gdeltproject.org/data/lookups/CAMEO.eventcodes.txt"
# Pinned to a release, so a refresh changes the points only when this line does.
NATURAL_EARTH_COUNTRIES_URL = (
    "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/v5.1.2/geojson/"
    "ne_10m_admin_0_countries.geojson"
)
NATURAL_EARTH_REGIONS_URL = (
    "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/v5.1.2/geojson/"
    "ne_10m_admin_1_states_provinces.geojson"
)

COUNTRY_FIELDS = (
    "iso2",
    "iso3",
    "iso_numeric",
    "fips",
    "country_name",
    "capital",
    "area_km2",
    "population",
    "continent_code",
)


def parse_geonames_countries(text: str) -> list[dict[str, str]]:
    rows = []
    for line in text.splitlines():
        if not line or line.startswith("#"):
            continue
        cols = line.split("\t")
        if len(cols) < 9:
            continue
        rows.append(dict(zip(COUNTRY_FIELDS, (c.strip() for c in cols[:9]), strict=True)))
    return rows


def parse_cameo_eventcodes(text: str) -> list[dict[str, str]]:
    rows = []
    for line in text.splitlines()[1:]:  # header: CAMEOEVENTCODE\tEVENTDESCRIPTION
        if "\t" not in line:
            continue
        code, description = line.split("\t", 1)
        rows.append({"event_code": code.strip(), "event_description": description.strip()})
    return rows


LABEL_POINT_FIELDS = ("country_iso3", "lat", "lon")


def _in_ring(x: float, y: float, ring: list[list[float]]) -> bool:
    """Ray casting on longitude/latitude: enough for a point well inside a country."""
    inside = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1], strict=True):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def _contains(geometry: dict[str, Any], x: float, y: float) -> bool:
    if geometry["type"] == "Polygon":
        polygons = [geometry["coordinates"]]
    else:
        polygons = geometry["coordinates"]
    return any(
        _in_ring(x, y, outer) and not any(_in_ring(x, y, hole) for hole in holes)
        for outer, *holes in polygons
    )


def parse_natural_earth_label_points(
    geojson: dict[str, Any], iso3_codes: set[str]
) -> list[dict[str, str]]:
    """The label point (``LABEL_Y``, ``LABEL_X``) of each country in ``iso3_codes``.

    GDELT's own point for a whole country is a centroid, which can fall in the sea (the
    United Kingdom's is in the Irish Sea). A label point outside the country's own shape
    (New Zealand's, between its islands) is left out, so dbt keeps GDELT's point there.
    ``ISO_A3`` is -99 for a few countries: France and Norway take ``ISO_A3_EH`` because it
    names the same unit (``ADM0_A3``); a dependency or a disputed area that names its
    sovereign there (Baikonur, Kazakhstan's) is not that country.
    """
    points: dict[str, dict[str, str]] = {}
    for feature in geojson["features"]:
        props = feature["properties"]
        iso3 = props["ISO_A3"]
        if iso3 == "-99" and props["ISO_A3_EH"] == props["ADM0_A3"]:
            iso3 = props["ISO_A3_EH"]
        if iso3 not in iso3_codes:
            continue
        if not _contains(feature["geometry"], props["LABEL_X"], props["LABEL_Y"]):
            continue
        if iso3 in points:
            raise ValueError(f"Natural Earth has two countries with ISO-3 {iso3}")
        points[iso3] = {
            "country_iso3": iso3,
            "lat": str(props["LABEL_Y"]),
            "lon": str(props["LABEL_X"]),
        }
    return sorted(points.values(), key=lambda row: row["country_iso3"])


REGION_FIELDS = ("region_id", "country_iso3", "region_name", "names", "lat", "lon")
REGION_NAME_FIELDS = ("name", "name_en", "gn_name", "woe_name")


def parse_natural_earth_regions(
    geojson: dict[str, Any], iso3_by_iso2: dict[str, str]
) -> list[dict[str, str]]:
    """Each first-level region (state, province, county) of a GeoNames country, by ISO-3
    (an ISO-2 column would lose Namibia's "NA" to the seed loader):
    its English name, the names a headline may use (``names``, separated by ``|``) and its
    label point. Unlike countries', regions' label points are kept even when the shapes
    say they fall outside (Andhra Pradesh's does): an island region's falls in its sea."""
    regions = []
    for feature in geojson["features"]:
        props = feature["properties"]
        iso2, lat, lon = props.get("iso_a2"), props.get("latitude"), props.get("longitude")
        if iso2 not in iso3_by_iso2 or lat is None or lon is None:
            continue
        names: dict[str, str] = {}
        candidates = [props.get(field) for field in REGION_NAME_FIELDS]
        candidates += (props.get("name_alt") or "").split("|")
        for name in candidates:
            name = (name or "").strip()
            if name and "|" not in name:
                names.setdefault(name.casefold(), name)
        if not names:
            continue
        regions.append(
            {
                "region_id": props["adm1_code"],
                "country_iso3": iso3_by_iso2[iso2],
                "region_name": (props.get("name_en") or props.get("name") or "").strip(),
                "names": "|".join(names.values()),
                "lat": str(lat),
                "lon": str(lon),
            }
        )
    if len({r["region_id"] for r in regions}) != len(regions):
        raise ValueError("Natural Earth has two regions with the same adm1_code")
    return sorted(regions, key=lambda row: row["region_id"])


def _write_csv(path: Path, fieldnames: tuple[str, ...], rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames, quoting=csv.QUOTE_MINIMAL)
        writer.writeheader()
        writer.writerows(rows)


def refresh_seeds(seeds_dir: Path, session: requests.Session | None = None) -> dict[str, int]:
    session = session or build_session()

    geo = session.get(GEONAMES_URL, timeout=60)
    geo.raise_for_status()
    countries = parse_geonames_countries(geo.text)
    _write_csv(seeds_dir / "ref_countries.csv", COUNTRY_FIELDS, countries)

    cameo = session.get(CAMEO_EVENTCODES_URL, timeout=60)
    cameo.raise_for_status()
    codes = parse_cameo_eventcodes(cameo.text)
    _write_csv(seeds_dir / "ref_cameo_event_codes.csv", ("event_code", "event_description"), codes)

    earth = session.get(NATURAL_EARTH_COUNTRIES_URL, timeout=120)
    earth.raise_for_status()
    points = parse_natural_earth_label_points(earth.json(), {c["iso3"] for c in countries})
    _write_csv(seeds_dir / "ref_country_label_points.csv", LABEL_POINT_FIELDS, points)

    states = session.get(NATURAL_EARTH_REGIONS_URL, timeout=300)
    states.raise_for_status()
    iso3_by_iso2 = {c["iso2"]: c["iso3"] for c in countries}
    regions = parse_natural_earth_regions(states.json(), iso3_by_iso2)
    _write_csv(seeds_dir / "ref_region_label_points.csv", REGION_FIELDS, regions)

    return {
        "ref_countries": len(countries),
        "ref_cameo_event_codes": len(codes),
        "ref_country_label_points": len(points),
        "ref_region_label_points": len(regions),
    }
