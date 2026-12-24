"""Portal URL classifier: real Brave result URLs (tests/fixtures/brave_results.json)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.agents.cleaning.triage import is_listing_url
from src.agents.sourcing.portals import classify

FIXTURE = json.loads((Path(__file__).parents[1] / "fixtures" / "brave_results.json").read_text(encoding="utf-8"))
URLS = [result["url"] for result in FIXTURE["results"]]


@pytest.mark.parametrize(
    ("url", "portal", "listing_id"),
    [
        ("https://www.bayut.sa/en/property/details-88100288.html", "bayut", "BAYUT-88100288"),
        ("https://bayut.sa/property/details-88100288.html", "bayut", "BAYUT-88100288"),
        ("https://sa.aqar.fm/en/apartment-for-sale/riyadh/north-of-riyadh/al-malqa/apartment-for-sale-6834776", "aqar", "AQAR-6834776"),
        ("https://sa.aqar.fm/فلل-للبيع/الرياض/6182933", "aqar", "AQAR-6182933"),
        ("https://www.propertyfinder.sa/en/plp/buy/apartment-for-sale-ar-riyadh-riyadh-al-malqa-51605080.html", "propertyfinder", "PF-51605080"),
        ("https://wasalt.sa/en/property/Saudi%20Arabia/apartment-with-3-bedrooms-5743435", "wasalt", "WASALT-5743435"),
        ("https://wasalt.sa/en/project/Riyadh/project-x-100192/villa-438-sqm-facing-west-on-18m-width-street-169929", "wasalt", "WASALT-169929"),
        ("https://dealapp.sa/en/ad-details/596630?cityName=Riyadh", "other", "DEALAPP-596630"),
        ("https://aqar.sa/listing/ryd-0001", "other", "AQAR-RYD-0001"),  # demo dataset
    ],
)
def test_single_listing_urls_are_recognised_with_ids(url: str, portal: str, listing_id: str) -> None:
    result = classify(url)
    assert (result.portal, result.is_single_listing, result.listing_id) == (portal, True, listing_id)
    assert is_listing_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "https://www.bayut.sa/en/for-sale/properties/riyadh/north-riyadh/al-olaya/page-2/",
        "https://www.bayut.sa/en/for-sale/villas/riyadh/north-riyadh/al-malqa/",
        "https://www.bayut.sa/blog/en/area-guides/al-malqa-riyadh/",
        "https://sa.aqar.fm/en/villa-for-sale/riyadh/170",
        "https://sa.aqar.fm/en/apartment-for-sale/riyadh/north-of-riyadh/al-malqa/2",
        "https://sa.aqar.fm/en/land-for-sale/riyadh/north-of-riyadh/al-malqa/3-streets",
        "https://sa.aqar.fm/en/building-for-sale/161",
        "https://www.propertyfinder.sa/en/buy/ar-riyadh/3-bedroom-apartments-for-sale-riyadh-al-malqa.html",
        "https://www.propertyfinder.sa/en/buy/ar-riyadh/apartments-for-sale-al-olaya.html",
        "https://wasalt.sa/en/villas-for-sale-in-north-riyadh-al-malqa",
        "https://wasalt.sa/en/apartments-for-sale-in-riyadh-for-sar-100k",
        "https://www.jamesedition.com/real_estate/villa-al-olaya-saudi-arabia",
        "https://rakez.sa/en/project/13537/",
        "https://example.com/listings/page-3",
        "not a url",
    ],
)
def test_index_pagination_and_filter_pages_are_rejected(url: str) -> None:
    result = classify(url)
    assert not result.is_single_listing and result.listing_id is None
    assert not is_listing_url(url)


def test_every_fixture_url_is_classified_as_in_the_diagnostic() -> None:
    singles = sorted(url for url in URLS if classify(url).is_single_listing)
    portals = {classify(url).portal for url in singles}
    assert len(singles) == 12  # 5 Bayut, 2 Aqar, 2 Property Finder, 2 Wasalt, 1 Dealapp
    assert portals == {"bayut", "aqar", "propertyfinder", "wasalt", "other"}


def test_host_matching_ignores_www_and_case() -> None:
    assert classify("https://WWW.Bayut.SA/en/property/details-88100288.html").portal == "bayut"
    assert classify("https://sa.bayut.com/en/property/details-88100288.html").portal == "other"  # not a real domain
