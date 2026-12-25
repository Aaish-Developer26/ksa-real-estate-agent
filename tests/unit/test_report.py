"""Report text: real listing ids with a separate Source line; no zero benchmarks."""

from __future__ import annotations

from src.core.state import AgentState, CleanedListing
from src.graph.report import (
    build_investment_report,
    build_no_data_report,
    funnel_line,
    split_benchmarks,
)


def listing(listing_id: str, district: str, url: str) -> CleanedListing:
    return CleanedListing(
        listing_id=listing_id, source_url=url, title_en="Villa", price_sar=1_400_000.0, area_sqm=200.0,
        price_per_sqm=7_000.0, district=district, property_type="villa", normalized_at="2026-11-05T09:00:00Z",
    )


STATE = AgentState(
    run_id="run-1",
    districts=["Olaya", "Al_Malqa", "KAFD"],
    district_benchmarks={"Olaya": 9_500.0, "Al_Malqa": 0.0},
    undervalued_listing_ids=["RYD-0007"],
    cleaned_listings=[listing("RYD-0007", "Olaya", "https://aqar.sa/listing/ryd-0007")],
    analysis_summary="Summary.",
    compliance_report="All clear.",
    data_funnel={"found": 5, "valid": 1, "dropped": 4,
                 "dropped_by_reason": {"missing_area": 3, "out_of_scope": 1, "missing_price": 0}},
)


def test_listing_section_shows_real_ids_with_source_on_its_own_line() -> None:
    report = build_investment_report(STATE)
    lines = report.splitlines()
    entry = next(i for i, line in enumerate(lines) if line.strip().startswith("RYD-0007"))
    assert "https://" not in lines[entry]
    assert lines[entry + 1].strip() == "Source: https://aqar.sa/listing/ryd-0007"
    assert "Listing IDs:" not in report


def test_districts_with_zero_or_missing_benchmark_are_never_printed() -> None:
    report = build_investment_report(STATE)
    benchmarks = report.split("DISTRICT BENCHMARKS")[1].split("INVESTMENT OPPORTUNITIES")[0]
    assert "Olaya: 9,500" in benchmarks
    assert "Al Malqa" not in report and "KAFD" not in report and ": 0" not in benchmarks
    assert "(2 selected district(s) had too few listings for a benchmark.)" in benchmarks


def test_split_benchmarks() -> None:
    assert split_benchmarks({"A": 5.0, "B": 0.0}, ["A", "C"]) == ({"A": 5.0}, ["B", "C"])


def test_funnel_line_lists_only_nonzero_reasons() -> None:
    assert funnel_line(STATE.data_funnel) == "Found 5 → valid 1 (dropped 4: missing area 3, outside selected districts 1)"
    assert funnel_line({}) == ""


def test_no_data_report_explains_why() -> None:
    report = build_no_data_report(STATE.model_copy(update={"data_funnel": {
        "found": 4, "valid": 0, "dropped": 4, "dropped_by_reason": {"missing_area": 4}}}))
    assert "NO USABLE LISTINGS" in report
    assert "Found 4 → valid 0 (dropped 4: missing area 4)" in report
    assert "no LLM calls" in report


# ── Phase 6E.3c report fixes ──────────────────────────────────────────

LIVE = CleanedListing(
    listing_id="BAYUT-88122941", source_url="https://www.bayut.sa/en/property/details-88122941.html",
    price_sar=3_165_000.0, area_sqm=575.0, price_per_sqm=5_504.0, district="Olaya", property_type="villa",
    portal="bayut", price_source="title", area_source="snippet",
)
LEGACY = CleanedListing(
    listing_id="https://www.propertyfinder.sa/en/buy/ar-riyadh/properties-for-sale-al-olaya.html",
    source_url="https://www.propertyfinder.sa/en/buy/ar-riyadh/properties-for-sale-al-olaya.html",
    price_sar=2_100_000.0, area_sqm=99.0, price_per_sqm=21_212.0, district="Olaya", property_type="apartment",
    portal="propertyfinder", price_source="snippet", area_source="snippet",
)


def test_opportunity_lines_show_short_ids_source_and_url_separately() -> None:
    from src.graph.report import opportunity_lines

    lines = opportunity_lines([LIVE.listing_id, LEGACY.listing_id], [LIVE, LEGACY])
    assert lines[0] == (
        "  BAYUT-88122941 — Olaya · villa · 5,504 SAR/m² · Bayut search result (price: title, area: snippet)"
    )
    assert lines[1] == "    Source: https://www.bayut.sa/en/property/details-88122941.html"
    assert lines[2].startswith("  propertyfinder.sa page — Olaya")
    assert all("https://" not in line for line in lines if not line.strip().startswith("Source:"))


def test_display_listing_id() -> None:
    from src.agents.sourcing.portals import display_listing_id

    assert display_listing_id("BAYUT-1") == "BAYUT-1"
    assert display_listing_id("https://www.bayut.sa/en/property/details-87677512.html") == "BAYUT-87677512"
    assert display_listing_id("https://rakez.sa/en/city/al-olaya/") == "rakez.sa page"


def test_data_source_section_for_live_and_demo_runs() -> None:
    live = build_investment_report(STATE.model_copy(update={"cleaned_listings": [LIVE, LEGACY]}))
    section = live.split("DATA SOURCE")[1].split("TOTAL LISTINGS")[0]
    assert "Portals: Bayut 1, Property Finder 1" in section
    assert "Price taken from: title 1, snippet 1 · area taken from: snippet 2" in section
    assert "figures come from public search-result snippets" in section
    demo = build_investment_report(STATE).split("DATA SOURCE")[1]
    assert "Demo dataset (mock listings)" in demo


def test_funnel_line_mentions_new_drop_reasons_and_flagged_outliers() -> None:
    funnel = {"found": 9, "valid": 7, "dropped": 2, "flagged_outliers": 1,
              "dropped_by_reason": {"implausible_area": 1, "implausible_price_per_sqm": 1}}
    assert funnel_line(funnel) == (
        "Found 9 → valid 7 (dropped 2: implausible area 1, implausible price/m² 1); "
        "1 flagged as price outliers (kept)"
    )
