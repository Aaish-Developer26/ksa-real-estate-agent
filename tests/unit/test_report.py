"""Report text: real listing ids with a separate Source line; no zero benchmarks."""

from __future__ import annotations

from src.core.state import AgentState, CleanedListing
from src.graph.report import build_investment_report, build_no_data_report, funnel_line, split_benchmarks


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


def test_zero_and_missing_benchmarks_move_to_insufficient_data() -> None:
    report = build_investment_report(STATE)
    benchmarks = report.split("DISTRICT BENCHMARKS")[1].split("INSUFFICIENT DATA")[0]
    insufficient = report.split("INSUFFICIENT DATA")[1].split("INVESTMENT OPPORTUNITIES")[0]
    assert "Olaya: 9,500" in benchmarks
    assert "Al Malqa" not in benchmarks and ": 0" not in benchmarks
    assert "Al Malqa" in insufficient and "KAFD" in insufficient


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
