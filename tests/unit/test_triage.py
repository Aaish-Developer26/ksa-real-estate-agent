"""Cleaning triage rules: URL heuristic, pre-LLM checks, scope, funnel shape."""

from __future__ import annotations

from collections import Counter

import pytest

from src.agents.cleaning.triage import (
    DROP_REASONS,
    build_funnel,
    is_listing_url,
    precheck,
    scope_check,
)


@pytest.mark.parametrize(
    "url",
    [
        "https://aqar.sa/listing/ryd-0001",
        "https://www.bayut.sa/en/property/details-8123456.html",
        "https://www.propertyfinder.sa/en/plp/buy/villa-for-sale-riyadh-olaya-1234.html",
        None,
        "",
    ],
)
def test_listing_urls_pass(url: str | None) -> None:
    assert is_listing_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "https://aqar.sa/",
        "https://www.bayut.sa/en/riyadh/villas-for-sale",
        "https://aqar.sa/search?q=olaya+villa",
        "https://www.arabnews.com/news/2024/real-estate-riyadh",
        "https://example.com/blog/riyadh-market-2026",
        "not a url",
        "ftp://aqar.sa/listing/1",
    ],
)
def test_non_listing_urls_fail(url: str) -> None:
    assert not is_listing_url(url)


def _entry(**overrides: object) -> dict[str, object]:
    entry: dict[str, object] = {"source_url": "https://aqar.sa/listing/1", "price_sar": 1_000_000.0, "area_sqm": 200.0}
    entry.update(overrides)
    return entry


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        ({}, None),
        ({"source_url": "https://aqar.sa/"}, "non_listing_url"),
        ({"price_sar": None}, "missing_price"),
        ({"price_sar": 0.0}, "missing_price"),
        ({"area_sqm": None}, "missing_area"),
        ({"price_sar": None, "area_sqm": None}, "missing_price"),  # first failing reason wins
    ],
)
def test_precheck(overrides: dict[str, object], reason: str | None) -> None:
    assert precheck(_entry(**overrides)) == reason


def test_scope_check() -> None:
    assert scope_check(None, ["Olaya"]) == "unknown_district"
    assert scope_check("KAFD", ["Olaya"]) == "out_of_scope"
    assert scope_check("Olaya", ["Olaya"]) is None
    assert scope_check("KAFD", []) is None


def test_funnel_lists_every_reason_in_order() -> None:
    funnel = build_funnel(10, 6, Counter({"missing_area": 3, "out_of_scope": 1}))
    assert funnel["found"] == 10 and funnel["valid"] == 6 and funnel["dropped"] == 4
    assert list(funnel["dropped_by_reason"]) == list(DROP_REASONS)
    assert funnel["dropped_by_reason"]["missing_area"] == 3
    assert funnel["dropped_by_reason"]["unknown_district"] == 0
