"""Phase 6E.3c risk calibration: evidence-based severities, market-level notes."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

from src.agents.risk.agent import (
    assess_listings,
    recommendation,
    risk_node,
    severity_counts,
    suspect_lines,
)
from src.core.state import AgentState, CleanedListing
from src.tools.compliance_tools import (
    check_rera_compliance,
    find_duplicates,
    foreign_ownership_scope,
    run_all_compliance_checks,
)


def listing(listing_id: str, district: str = "Olaya", **extra: Any) -> CleanedListing:
    values: dict[str, Any] = {
        "listing_id": listing_id, "source_url": f"https://www.bayut.sa/en/property/details-{listing_id[6:]}.html",
        "price_sar": 3_000_000.0, "area_sqm": 300.0, "price_per_sqm": 10_000.0, "district": district,
        "property_type": "villa", "is_foreign_ownership_restricted": district not in {"KAFD"},
        "portal": "bayut", "price_source": "title", "area_source": "snippet", **extra,
    }
    return CleanedListing(**values)


def by_type(flags: list[Any]) -> dict[str, str]:
    return {flag.flag_type: flag.severity for flag in flags}


# ── RERA ──────────────────────────────────────────────────────────────


def test_snippet_without_rera_is_unverified_low() -> None:
    flag = check_rera_compliance("BAYUT-1", None, from_snippet=True)
    assert flag is not None and (flag["flag_type"], flag["severity"]) == ("rera_unverified", "low")
    assert "unverified" in flag["description"]


def test_unverified_rera_is_raised_only_with_a_real_signal() -> None:
    flag = check_rera_compliance("BAYUT-1", None, from_snippet=True, signals=["price outlier"])
    assert flag is not None and flag["severity"] == "high" and "price outlier" in flag["description"]


def test_dataset_listing_without_rera_keeps_missing_rera_high() -> None:
    flag = check_rera_compliance("RYD-1", None, from_snippet=False)
    assert flag is not None and (flag["flag_type"], flag["severity"]) == ("missing_rera", "high")


def test_rera_present_raises_nothing() -> None:
    assert check_rera_compliance("BAYUT-1", "1234567890", from_snippet=True, signals=["price outlier"]) is None


# ── Duplicates and outliers ───────────────────────────────────────────


def test_duplicates_match_district_price_and_area() -> None:
    listings = [listing("BAYUT-1"), listing("BAYUT-2"), listing("BAYUT-3", price_sar=3_100_000.0),
                listing("BAYUT-4", district="Al_Malqa")]
    assert find_duplicates(listings) == {"BAYUT-2": "BAYUT-1"}


def test_duplicate_and_outlier_raise_unverified_rera_to_high() -> None:
    flags = run_all_compliance_checks(
        "BAYUT-2", None, False, "Olaya", "villa", True,
        from_snippet=True, duplicate_of="BAYUT-1", include_foreign_flag=False,
    )
    assert {f["flag_type"]: f["severity"] for f in flags} == {"rera_unverified": "high", "duplicate_listing": "medium"}
    flags = run_all_compliance_checks(
        "BAYUT-5", None, False, "Olaya", "villa", True,
        from_snippet=True, is_price_outlier=True, outlier_reason="price/m² 31,000 SAR is far above",
        include_foreign_flag=False,
    )
    types = {f["flag_type"]: f for f in flags}
    assert types["rera_unverified"]["severity"] == "high"
    assert types["price_outlier"]["severity"] == "medium"
    assert types["price_outlier"]["description"].startswith("Suspect — verify: price/m² 31,000")


# ── Foreign ownership ─────────────────────────────────────────────────


def test_foreign_ownership_scope() -> None:
    assert foreign_ownership_scope([listing("BAYUT-1"), listing("BAYUT-2", "Al_Malqa")]) == "all"
    assert foreign_ownership_scope([listing("BAYUT-1"), listing("BAYUT-2", "KAFD")]) == "some"
    assert foreign_ownership_scope([listing("BAYUT-2", "KAFD")]) == "none"


def test_restriction_on_every_listing_becomes_a_market_note() -> None:
    flags, notes = assess_listings([listing("BAYUT-1"), listing("BAYUT-2", "Al_Malqa", price_sar=1.0)])
    assert "foreign_ownership_restricted" not in {flag.flag_type for flag in flags}
    assert len(notes) == 1 and "Al Malqa, Olaya" in notes[0] and "every listing" in notes[0]


def test_restriction_that_differs_by_listing_stays_per_listing() -> None:
    flags, notes = assess_listings([listing("BAYUT-1"), listing("BAYUT-2", "KAFD", price_sar=1.0)])
    restricted = [flag for flag in flags if flag.flag_type == "foreign_ownership_restricted"]
    assert [(flag.listing_id, flag.severity) for flag in restricted] == [("BAYUT-1", "medium")]
    assert notes == []


# ── Run-level levels and report ───────────────────────────────────────


def highest(flags: list[Any], listing_id: str) -> str:
    order = ["none", "low", "medium", "high", "critical"]
    levels = [flag.severity for flag in flags if flag.listing_id == listing_id]
    return max(levels, key=order.index, default="none")


def test_typical_live_run_is_no_longer_all_high() -> None:
    listings = [listing(f"BAYUT-{i}", price_sar=3_000_000.0 + i) for i in range(4)]
    listings.append(listing("BAYUT-9", price_sar=9_300_000.0, price_per_sqm=31_000.0,
                            is_price_outlier=True, outlier_reason="price/m² 31,000 SAR is far above"))
    flags, _ = assess_listings(listings)
    assert [highest(flags, item.listing_id) for item in listings] == ["low", "low", "low", "low", "high"]
    assert severity_counts(flags) == {"critical": 0, "high": 1, "medium": 1, "low": 4}


def test_suspect_lines_use_short_ids_and_separate_urls() -> None:
    lines = suspect_lines([listing("BAYUT-88122933", is_price_outlier=True, outlier_reason="too high"),
                           listing("BAYUT-1")])
    assert lines == [
        "  BAYUT-88122933 — suspect, verify: too high",
        "    Source: https://www.bayut.sa/en/property/details-88122933.html",
    ]


def test_recommendation_thresholds() -> None:
    base = {"critical": 0, "high": 0, "medium": 0, "low": 3}
    assert recommendation(base) == "CLEAR TO PROCEED"
    assert recommendation({**base, "medium": 1}) == "PROCEED WITH CAUTION"
    assert recommendation({**base, "critical": 1}) == "DO NOT PROCEED"


async def test_risk_node_report_lists_suspects_and_market_notes() -> None:
    listings = [listing("BAYUT-1"), listing("BAYUT-2", price_sar=1.0),
                listing("BAYUT-3", price_sar=2.0, is_price_outlier=True, outlier_reason="far above")]
    response = MagicMock()
    response.choices = [MagicMock(message=MagicMock(content="Narrative."))]
    with patch("src.core.llm.acompletion", AsyncMock(return_value=response)) as completion:
        result = await risk_node(AgentState(run_id="r", cleaned_listings=listings))
    report = result["compliance_report"]
    assert "Suspect — verify:\n  BAYUT-3 — suspect, verify: far above" in report
    assert "Market notes:\n  Foreign ownership:" in report
    assert report.endswith("Narrative.")
    assert result["market_notes"] and completion.await_count == 1


async def test_risk_node_falls_back_to_deterministic_narrative() -> None:
    with patch("src.core.llm.acompletion", AsyncMock(side_effect=RuntimeError("down"))):
        result = await risk_node(AgentState(run_id="r", cleaned_listings=[listing("BAYUT-1")]))
    assert "Most common: rera unverified (1)" in result["compliance_report"]
    assert "Recommendation: CLEAR TO PROCEED." in result["compliance_report"]
