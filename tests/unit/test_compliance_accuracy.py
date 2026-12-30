"""Phase 6E.3d: Riyadh-only district matching, licence text, neutral report wording."""

from __future__ import annotations

from typing import Any

import pytest

from src.agents.sourcing.extraction import (
    extract_fields,
    has_riyadh_context,
    parse_ad_licence,
    resolve_district,
)
from src.agents.sourcing.live import _usability, build_raw_listing
from src.agents.sourcing.portals import classify
from src.api.schemas.analytics import AnalyticsListing
from src.core.state import AgentState, CleanedListing
from src.graph.report import (
    LICENCE_NOTE,
    build_investment_report,
    data_source_lines,
    market_summary,
)
from src.mcp_servers.postgres_server import analytics_repository as analytics

# The real result that was wrongly matched to Riyadh's Al Nakheel in 6E.3c.
RUMAH = {
    "url": "https://www.bayut.sa/en/property/details-88053218.html",
    "title": "Villa in Al Nakhil, Rumah at 800,000 - 12 Photos - 88053218 | Bayut KSA",
    "snippet": "7 bed 3 bath, 620 sqm villa for sale in Al Nakhil, Rumah for 800,000 SAR | "
               "This 7-bedroom villa located in Al Nakheel, Ramah offers a spacious and…",
}


# ── District matching needs Riyadh context ────────────────────────────


def test_al_nakhil_rumah_is_rejected_as_not_riyadh() -> None:
    fields = extract_fields("bayut", RUMAH["title"], RUMAH["snippet"], "/en/property/details-88053218.html")
    assert (fields.district, fields.place_issue) == (None, "not_riyadh")
    assert fields.price_sar == 800_000 and fields.area_sqm == 620  # values parsed, place rejected
    assert _usability(classify(RUMAH["url"]), fields, ["Al_Nakheel"]) == "not_riyadh"


def test_al_nakhil_north_riyadh_is_accepted() -> None:
    title = "Complex in Al Nakhil, North Riyadh at 950,000 - 1 Photos - 88102545 | Bayut"
    assert resolve_district("bayut", title, "", "") == ("Al_Nakheel", None)


def test_bayut_district_comes_from_the_title_location_only() -> None:
    # Al Yasmin listing whose snippet mentions Olaya: not an Olaya listing.
    title = "Villa in Al Yasmin, North Riyadh at 3,899,000 - 11 Photos - 88102409 | Bayut"
    snippet = "Modern villa 15 minutes from Olaya, 375 sqm"
    assert resolve_district("bayut", title, snippet, "") == (None, None)  # unknown_district, not Olaya


def test_other_portals_need_riyadh_in_title_snippet_or_url() -> None:
    path = "/en/apartment-for-sale/riyadh/north-of-riyadh/al-malqa/apartment-for-sale-6915364"
    assert resolve_district("aqar", "Apartment for sale in Al Malqa", "", path) == ("Al_Malqa", None)
    assert resolve_district("wasalt", "Villa in Al Malqa", "near the park", "/en/property/x/villa-123456") == (
        None, "not_riyadh",
    )
    assert resolve_district("propertyfinder", "Villa | حي الملقا، الرياض", "", "") == ("Al_Malqa", None)


@pytest.mark.parametrize(
    ("texts", "expected"),
    [(("North Riyadh",), True), (("ar-riyadh-al-olaya",), True), (("الرياض",), True),
     (("Rumah", "Ramah"), False), (("Riyadhville is not a word",), True), (("",), False)],
)
def test_riyadh_context(texts: tuple[str, ...], expected: bool) -> None:
    assert has_riyadh_context(*texts) is expected


# ── Advertisement licence kept as text ────────────────────────────────


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Ad License No. 7200123456 | Villa in Al Malqa", "7200123456"),
        ("FAL licence: 1200001234", "1200001234"),
        ("رقم الترخيص: 7100022233", "7100022233"),
        ("رقم ترخيص الإعلان: 7100022233", "7100022233"),
        ("licence holder since 2019", None),
        ("Licensed agent, call 0501234567", None),
        ("Villa for sale in Al Malqa", None),
    ],
)
def test_parse_ad_licence(text: str, expected: str | None) -> None:
    assert parse_ad_licence(text) == expected


def test_licence_number_flows_into_the_raw_listing() -> None:
    hit = {"url": "https://www.bayut.sa/en/property/details-88100288.html",
           "title": "Villa in Al Malqa, North Riyadh at 3,800,000 - 28 Photos - 88100288 | Bayut",
           "snippet": "340 sqm villa | Ad License No. 7200123456"}
    fields = extract_fields("bayut", hit["title"], hit["snippet"])
    raw = build_raw_listing(hit, classify(hit["url"]), fields)
    assert raw.ad_licence_number == "7200123456"


# ── Report: deterministic market summary and REGA note ────────────────


def cleaned(listing_id: str, district: str, **extra: Any) -> CleanedListing:
    return CleanedListing(listing_id=listing_id, price_sar=3e6, area_sqm=300, price_per_sqm=10_000,
                          district=district, property_type="villa", portal="bayut",
                          price_source="title", area_source="snippet", **extra)


STATE = AgentState(
    run_id="r", use_mock_data=False, districts=["Olaya", "Al_Malqa", "KAFD"],
    district_benchmarks={"Olaya": 9_474.71, "Al_Malqa": 0.0},
    benchmark_listing_counts={"Olaya": 7},
    undervalued_listing_ids=["BAYUT-1"],
    cleaned_listings=[cleaned("BAYUT-1", "Olaya"), cleaned("BAYUT-2", "Olaya", is_price_outlier=True,
                                                           outlier_reason="x"), cleaned("BAYUT-3", "Al_Malqa")],
    analysis_summary="LLM says Al_Malqa is not an approved zone and CLEAR TO PROCEED.",
)


def test_market_summary_is_built_in_code_from_benchmarks() -> None:
    assert market_summary(STATE) == (
        "Olaya: benchmark 9,475 SAR/m² (median of 7 live listings, outliers excluded); 2 listing(s) in this run, "
        "1 at least 20% below the benchmark, 1 flagged as price outliers. "
        "2 other selected district(s) had too few listings for a benchmark."
    )


def test_report_never_uses_llm_summary_or_underscored_names() -> None:
    report = build_investment_report(STATE)
    market = report.split("MARKET ANALYSIS")[1].split("DISTRICT")[0]
    assert "LLM says" not in market and "_" not in market
    # The commentary appears only in its own labeled section (6E.3e).
    assert report.count("LLM says") == 1
    assert "LLM says" in report.split("ANALYST COMMENTARY")[1].split("COMPLIANCE SUMMARY")[0]
    assert "Al Malqa" not in report.split("MARKET ANALYSIS")[1].split("INVESTMENT OPPORTUNITIES")[0]


def test_market_summary_without_any_benchmark() -> None:
    state = STATE.model_copy(update={"district_benchmarks": {}})
    assert market_summary(state) == "No selected district had enough listings for a benchmark."


def test_demo_summary_names_the_demo_source() -> None:
    state = STATE.model_copy(update={"use_mock_data": True})
    assert "median of 7 demo listings" in market_summary(state)


def test_data_source_carries_one_rega_licence_note() -> None:
    lines = data_source_lines(STATE)
    text = "\n".join(lines)
    assert text.count("REGA's advertisement licence inquiry") == 1
    assert all(line in lines for line in LICENCE_NOTE)
    assert "show a licence number" not in text
    with_licence = STATE.model_copy(update={"cleaned_listings": [cleaned("BAYUT-1", "Olaya",
                                                                          ad_licence_number="7200123456")]})
    assert "1 listing(s) show a licence number in the listing text (kept as text, not verified)." in "\n".join(
        data_source_lines(with_licence)
    )
    assert "RERA" not in build_investment_report(STATE)


# ── API / analytics no longer serve RERA or zone claims ───────────────


def test_api_listing_has_no_rera_or_foreign_fields() -> None:
    fields = set(AnalyticsListing.model_fields)
    assert "rera_number" not in fields and "is_foreign_ownership_restricted" not in fields
    assert "ad_licence_number" in fields


def test_retired_flag_types_are_filtered_from_every_flag_query() -> None:
    assert set(analytics.RETIRED_FLAG_TYPES) == {"missing_rera", "rera_unverified", "foreign_ownership_restricted"}
    for sql in (analytics._KPI_SQL, analytics._PAGE_FLAGS_SQL, analytics._LISTING_FLAGS_SQL):
        assert "cf.flag_type NOT IN ('missing_rera', 'rera_unverified', 'foreign_ownership_restricted')" in sql
    assert "rera_number" not in analytics._LATEST_SQL
    assert "is_foreign_ownership_restricted" not in analytics._LATEST_SQL
