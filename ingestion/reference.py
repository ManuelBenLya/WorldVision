"""Build the dbt reference seeds from public sources.

* GeoNames ``countryInfo.txt`` (CC BY 4.0): ISO-2, ISO-3 and **FIPS 10-4** per country.
  GDELT geolocates with FIPS codes, so this table bridges FIPS → ISO-3.
* CAMEO code table published by GDELT.

The resulting CSVs are versioned in ``transform/seeds`` so the pipeline is reproducible
offline; this module is only needed to refresh them.
"""

from __future__ import annotations

import csv
from pathlib import Path

import requests

from ingestion.http import build_session

GEONAMES_URL = "https://download.geonames.org/export/dump/countryInfo.txt"
CAMEO_EVENTCODES_URL = "https://www.gdeltproject.org/data/lookups/CAMEO.eventcodes.txt"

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

    return {"ref_countries": len(countries), "ref_cameo_event_codes": len(codes)}
