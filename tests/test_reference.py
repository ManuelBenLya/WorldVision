from ingestion.reference import (
    parse_cameo_eventcodes,
    parse_geonames_countries,
    parse_natural_earth_label_points,
    parse_natural_earth_regions,
)

GEONAMES_SAMPLE = (
    "# comment\n"
    "#ISO\tISO3\tISO-Numeric\tfips\tCountry\tCapital\tArea(in sq km)\tPopulation\tContinent\n"
    "NA\tNAM\t516\tWA\tNamibia\tWindhoek\t825418\t3092816\tAF\t.na\n"
    "RS\tSRB\t688\tRI\tSerbia\tBelgrade\t88361\t6982084\tEU\t.rs\n"
    "AX\tALA\t248\t\tAland Islands\tMariehamn\t1580\t26711\tEU\t.ax\n"
)


def test_parse_geonames_keeps_literal_na_and_empty_fips():
    rows = parse_geonames_countries(GEONAMES_SAMPLE)
    assert [r["iso3"] for r in rows] == ["NAM", "SRB", "ALA"]
    assert rows[0]["iso2"] == "NA"  # Namibia, not a null
    assert rows[1]["fips"] == "RI"
    assert rows[2]["fips"] == ""


def test_parse_cameo_eventcodes_keeps_leading_zeros():
    text = "CAMEOEVENTCODE\tEVENTDESCRIPTION\n01\tMAKE PUBLIC STATEMENT\n010\tMake statement\n"
    assert parse_cameo_eventcodes(text) == [
        {"event_code": "01", "event_description": "MAKE PUBLIC STATEMENT"},
        {"event_code": "010", "event_description": "Make statement"},
    ]


def _square(lon: float, lat: float) -> list[list[float]]:
    """A ring of side 2 degrees around (lon, lat)."""
    return [[lon - 1, lat - 1], [lon + 1, lat - 1], [lon + 1, lat + 1], [lon - 1, lat + 1]]


def _country(adm0: str, iso3: str, iso3_eh: str, lon: float, lat: float, geometry=None) -> dict:
    props = {"ADM0_A3": adm0, "ISO_A3": iso3, "ISO_A3_EH": iso3_eh, "LABEL_X": lon, "LABEL_Y": lat}
    geometry = geometry or {"type": "Polygon", "coordinates": [_square(lon, lat)]}
    return {"type": "Feature", "properties": props, "geometry": geometry}


def test_label_points_take_iso_a3_eh_only_for_the_same_unit():
    geojson = {
        "features": [
            _country("GBR", "GBR", "GBR", -2.116346, 54.402739),
            _country("FRA", "-99", "FRA", 2.552275, 46.696113),  # ISO_A3 missing
            _country("KAB", "-99", "KAZ", 63.383897, 45.978332),  # Baikonur, not Kazakhstan
            _country("KOS", "-99", "-99", 20.860719, 42.593587),
            _country("ATA", "ATA", "ATA", 0.0, -80.0),  # not a GeoNames country here
        ]
    }
    rows = parse_natural_earth_label_points(geojson, {"GBR", "FRA", "KAZ"})
    assert rows == [
        {"country_iso3": "FRA", "lat": "46.696113", "lon": "2.552275"},
        {"country_iso3": "GBR", "lat": "54.402739", "lon": "-2.116346"},
    ]


def test_label_points_left_out_when_outside_the_country():
    # Two islands with the label between them (New Zealand), and a lake (a hole) under the
    # label of the other country.
    islands = {"type": "MultiPolygon", "coordinates": [[_square(170, -44)], [_square(176, -38)]]}
    lake = {"type": "Polygon", "coordinates": [_square(30, 0), _square(30, 0)[::-1]]}
    geojson = {
        "features": [
            _country("NZL", "NZL", "NZL", 173.0, -41.0, islands),
            _country("UGA", "UGA", "UGA", 30.0, 0.0, lake),
        ]
    }
    assert parse_natural_earth_label_points(geojson, {"NZL", "UGA"}) == []


def _region(props: dict) -> dict:
    return {"type": "Feature", "properties": props, "geometry": None}


def test_regions_keep_the_names_a_headline_may_use_and_their_label_point():
    geojson = {
        "features": [
            _region(
                {
                    "adm1_code": "IND-2444",
                    "iso_a2": "IN",
                    "name": "Odisha",
                    "name_en": "Odisha",
                    "gn_name": "State of Odisha",
                    "woe_name": "Orissa",
                    "name_alt": "Orissa|odisha",
                    "latitude": 20.625,
                    "longitude": 84.4341,
                }
            ),
            _region(
                {
                    "adm1_code": "USA-3520",
                    "iso_a2": "US",
                    "name": "Arizona",
                    "name_en": None,
                    "gn_name": "Arizona",
                    "woe_name": "Arizona",
                    "name_alt": "AZ|Ariz.",
                    "latitude": 34.3046,
                    "longitude": -111.935,
                }
            ),
            # Not a country of ref_countries, and a region without a label point.
            _region({"adm1_code": "X-1", "iso_a2": "-1", "name": "Somaliland"}),
            _region({"adm1_code": "X-2", "iso_a2": "US", "name": "Nowhere", "latitude": None}),
        ]
    }
    assert parse_natural_earth_regions(geojson, {"IN": "IND", "US": "USA"}) == [
        {
            "region_id": "IND-2444",
            "country_iso3": "IND",
            "region_name": "Odisha",
            "names": "Odisha|State of Odisha|Orissa",
            "lat": "20.625",
            "lon": "84.4341",
        },
        {
            "region_id": "USA-3520",
            "country_iso3": "USA",
            "region_name": "Arizona",
            "names": "Arizona|AZ|Ariz.",
            "lat": "34.3046",
            "lon": "-111.935",
        },
    ]
