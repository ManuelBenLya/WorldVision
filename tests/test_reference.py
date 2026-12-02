from ingestion.reference import parse_cameo_eventcodes, parse_geonames_countries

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
