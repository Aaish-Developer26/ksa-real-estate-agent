"""Deterministic price/area extraction from search titles and snippets."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.agents.sourcing.extraction import (
    clean_text,
    extract_fields,
    infer_property_type,
    parse_area,
    parse_price,
)

FIXTURE = {
    result["url"]: result
    for result in json.loads((Path(__file__).parents[1] / "fixtures" / "brave_results.json").read_text(encoding="utf-8"))["results"]
}


def fixture_fields(url: str, portal: str) -> object:
    hit = FIXTURE[url]
    return extract_fields(portal, hit["title"], hit["snippet"])  # type: ignore[arg-type]


def test_bayut_price_from_title_area_from_snippet() -> None:
    # Title: "Villa in Al Malqa, North Riyadh at 3,800,000 - 28 Photos - 88100288"
    # Snippet: "4 bed 5 bath, 340 sqm villa for sale … for <strong>3,800,000 SAR</strong>"
    fields = fixture_fields("https://www.bayut.sa/en/property/details-88100288.html", "bayut")
    assert (fields.price_sar, fields.price_source) == (3_800_000.0, "title")  # type: ignore[attr-defined]
    assert (fields.area_sqm, fields.area_source) == (340.0, "snippet")  # type: ignore[attr-defined]
    assert fields.district == "Al_Malqa" and fields.property_type == "villa"  # type: ignore[attr-defined]


def test_bayut_sqft_area_is_suspect_not_used() -> None:
    # "Studio, 109 sqft apartment … for 1,350,000 SAR" — 109 sqft (10 m²) for 1.35M SAR is a mislabelled m² value.
    fields = fixture_fields("https://www.bayut.sa/en/property/details-88123357.html", "bayut")
    assert fields.price_sar == 1_350_000.0  # type: ignore[attr-defined]
    assert fields.area_sqm is None and fields.area_issue == "sqft_suspect"  # type: ignore[attr-defined]


def test_aqar_uses_the_title_only() -> None:
    # Title: "… 3 bedrooms, 136 m² - #6834776"; snippet: "SAR 1,490,000 133m² · SAR 1,350,000" (other listings).
    fields = fixture_fields(
        "https://sa.aqar.fm/en/apartment-for-sale/riyadh/north-of-riyadh/al-malqa/apartment-for-sale-6834776", "aqar"
    )
    assert (fields.area_sqm, fields.area_source) == (136.0, "title")  # type: ignore[attr-defined]
    assert fields.price_sar is None  # the snippet's SAR 1,490,000 belongs to another listing  # type: ignore[attr-defined]


def test_property_finder_snippet_price_not_the_per_sqm_rate() -> None:
    # "1,250,000 SAR · 143 sqm · Price per area · 8,741 SAR/sqm"
    fields = fixture_fields(
        "https://www.propertyfinder.sa/en/plp/buy/apartment-for-sale-ar-riyadh-riyadh-al-malqa-51605080.html", "propertyfinder"
    )
    assert (fields.price_sar, fields.price_source) == (1_250_000.0, "snippet")  # type: ignore[attr-defined]
    assert (fields.area_sqm, fields.area_source) == (143.0, "snippet")  # type: ignore[attr-defined]
    assert parse_price("Price per area · 8,741 SAR/sqm") is None


@pytest.mark.parametrize(
    ("text", "price"),
    [
        ("السعر ١٬٢٥٠٬٠٠٠ ريال", 1_250_000.0),
        ("SAR 1,490,000", 1_490_000.0),
        ("Asking Price: SAR 1250000", 1_250_000.0),
        ("for 3,165,000 SAR |", 3_165_000.0),
        ("Sale at 63 million", 63_000_000.0),
        ("السعر ٢٫٥ مليون ريال", 2_500_000.0),
        ("\u20c1 4,900,000", 4_900_000.0),
        ("3 bedrooms, 2 bathrooms", None),
        ("SAR 500", None),  # below the sanity floor
    ],
)
def test_parse_price(text: str, price: float | None) -> None:
    assert parse_price(clean_text(text)) == price


@pytest.mark.parametrize(
    ("text", "area"),
    [
        ("المساحة ٣٤٠ م²", 340.0),
        ("مساحة 437 متر مربع", 437.0),
        ("2,500m² · 20m", 2_500.0),
        ("Built up Area: 152 SQM", 152.0),
        ("Area: 600 Square Meters", 600.0),
        ("80 sqm", 80.0),
        ("street width 20m", None),  # a bare "m" is a width, not an area
        ("2,805 sqft", None),
    ],
)
def test_parse_area(text: str, area: float | None) -> None:
    assert parse_area(clean_text(text)) == area


def test_clean_text_strips_tags_entities_and_arabic_digits() -> None:
    assert clean_text("<strong>٣٬٨٠٠٬٠٠٠ SAR</strong> &amp; more") == "3,800,000 SAR & more"


def test_property_type_keywords_english_and_arabic() -> None:
    assert infer_property_type("Floor in Al Malqa") == "floor"
    assert infer_property_type("شقة للبيع في حي العليا") == "apartment"
    assert infer_property_type("nothing here", "/en/villa-for-sale/riyadh") == "villa"
    assert infer_property_type("") is None


def test_district_comes_from_url_path_when_text_has_none() -> None:
    fields = extract_fields("aqar", "Apartment for Sale - 3 bedrooms, 136 m²", "", "/en/apartment-for-sale/riyadh/north-of-riyadh/al-malqa/x-6834776")
    assert fields.district == "Al_Malqa"
