"""Risk agent (6E.3c/d): evidence-only flags, neutral zone note, snippet-fit verdict, no LLM."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, patch

from src.agents.risk.agent import (
    VERDICT_CLEAR,
    VERDICT_CRITICAL,
    VERDICT_SUSPECT,
    assess_listings,
    recommendation,
    risk_node,
    severity_counts,
    suspect_lines,
)
from src.core.ownership_zones import (
    OWNERSHIP_NOTE,
    ZONE_STATUS,
    ownership_note,
    zone_status,
)
from src.core.state import AgentState, CleanedListing
from src.tools.compliance_tools import find_duplicates, run_all_compliance_checks


def listing(listing_id: str, district: str = "Olaya", **extra: Any) -> CleanedListing:
    values: dict[str, Any] = {
        "listing_id": listing_id, "source_url": f"https://www.bayut.sa/en/property/details-{listing_id[6:]}.html",
        "price_sar": 3_000_000.0, "area_sqm": 300.0, "price_per_sqm": 10_000.0, "district": district,
        "property_type": "villa", "portal": "bayut", "price_source": "title", "area_source": "snippet", **extra,
    }
    return CleanedListing(**values)


def highest(flags: list[Any], listing_id: str) -> str:
    order = ["none", "low", "medium", "high", "critical"]
    levels = [flag.severity for flag in flags if flag.listing_id == listing_id]
    return max(levels, key=order.index, default="none")


# ── No licence / zone flags per listing ───────────────────────────────


def test_plain_snippet_listing_gets_no_flags() -> None:
    flags, _ = assess_listings([listing("BAYUT-1")])
    assert flags == []


def test_no_retired_flag_types_are_raised() -> None:
    listings = [listing(f"BAYUT-{i}", district=d, price_sar=3e6 + i) for i, d in enumerate(["Olaya", "KAFD"])]
    flags, _ = assess_listings(listings)
    assert not {flag.flag_type for flag in flags} & {"missing_rera", "rera_unverified", "foreign_ownership_restricted"}


# ── Duplicates and outliers ───────────────────────────────────────────


def test_duplicates_match_district_price_and_area() -> None:
    listings = [listing("BAYUT-1"), listing("BAYUT-2"), listing("BAYUT-3", price_sar=3_100_000.0),
                listing("BAYUT-4", district="Al_Malqa")]
    assert find_duplicates(listings) == {"BAYUT-2": "BAYUT-1"}


def test_duplicate_and_outlier_are_medium_suspects() -> None:
    flags = run_all_compliance_checks("BAYUT-2", False, "villa", duplicate_of="BAYUT-1")
    assert {f["flag_type"]: f["severity"] for f in flags} == {"duplicate_listing": "medium"}
    flags = run_all_compliance_checks(
        "BAYUT-5", False, "villa", is_price_outlier=True, outlier_reason="price/m² 31,000 SAR is far above"
    )
    assert flags[0]["flag_type"] == "price_outlier" and flags[0]["severity"] == "medium"
    assert flags[0]["description"].startswith("Suspect — verify: price/m² 31,000")


def test_typical_live_run_risk_levels() -> None:
    listings = [listing(f"BAYUT-{i}", price_sar=3_000_000.0 + i) for i in range(4)]
    listings.append(listing("BAYUT-9", price_sar=9_300_000.0, price_per_sqm=31_000.0,
                            is_price_outlier=True, outlier_reason="far above"))
    flags, _ = assess_listings(listings)
    assert [highest(flags, item.listing_id) for item in listings] == ["none"] * 4 + ["medium"]
    assert severity_counts(flags) == {"critical": 0, "high": 0, "medium": 1, "low": 0}


# ── Non-Saudi ownership zones: neutral, never inside/outside ──────────


def test_zone_status_is_always_unverified() -> None:
    assert set(ZONE_STATUS.values()) == {"unverified"}
    assert zone_status("Olaya") == "unverified" and zone_status("Somewhere_New") == "unverified"


def test_ownership_note_is_neutral_and_names_rega() -> None:
    note = ownership_note(["Al_Malqa", "Olaya", "Al_Malqa"])
    assert note.startswith(OWNERSHIP_NOTE)
    assert "in force since January 2026" in note and "REGA-designated zones" in note and "zone map" in note
    assert "Zone status in this run — Al Malqa: unverified, Olaya: unverified." in note
    lowered = note.lower()
    assert "approved zone" not in lowered and "not an approved" not in lowered and "kafd" not in lowered
    assert "dq" not in lowered.split()


def test_market_note_once_per_run_never_per_listing() -> None:
    flags, notes = assess_listings([listing("BAYUT-1"), listing("BAYUT-2", "Al_Malqa", price_sar=1.0)])
    assert len(notes) == 1 and "Al Malqa: unverified" in notes[0]
    assert flags == []


# ── Verdict and report ────────────────────────────────────────────────


def test_verdict_wording_fits_snippet_data() -> None:
    base = {"critical": 0, "high": 0, "medium": 0, "low": 3}
    assert recommendation(base) == VERDICT_CLEAR == "No automated red flags — verify each listing on the source page"
    assert recommendation({**base, "medium": 1}) == VERDICT_SUSPECT
    assert recommendation({**base, "critical": 1}) == VERDICT_CRITICAL
    assert all("CLEAR TO PROCEED" not in text for text in (VERDICT_CLEAR, VERDICT_SUSPECT, VERDICT_CRITICAL))


def test_suspect_lines_use_short_ids_and_separate_urls() -> None:
    lines = suspect_lines([listing("BAYUT-88122933", is_price_outlier=True, outlier_reason="too high"),
                           listing("BAYUT-1")])
    assert lines == [
        "  BAYUT-88122933 — suspect, verify: too high",
        "    Source: https://www.bayut.sa/en/property/details-88122933.html",
    ]


async def test_risk_node_is_deterministic_and_makes_no_llm_call() -> None:
    listings = [listing("BAYUT-1"), listing("BAYUT-2", price_sar=1.0),
                listing("BAYUT-3", price_sar=2.0, is_price_outlier=True, outlier_reason="far above")]
    with patch("src.core.llm.acompletion", AsyncMock()) as completion:
        result = await risk_node(AgentState(run_id="r", cleaned_listings=listings))
    completion.assert_not_awaited()
    report = result["compliance_report"]
    assert "Suspect — verify:\n  BAYUT-3 — suspect, verify: far above" in report
    assert "Market notes:\n  Non-Saudi ownership:" in report
    assert report.endswith(f"Verdict: {VERDICT_SUSPECT}.")
    assert "RERA" not in report and "CLEAR TO PROCEED" not in report


async def test_clean_run_verdict() -> None:
    result = await risk_node(AgentState(run_id="r", cleaned_listings=[listing("BAYUT-1")]))
    assert result["compliance_report"].endswith(f"Flags found: none. Verdict: {VERDICT_CLEAR}.")
