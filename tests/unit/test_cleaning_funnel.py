"""Cleaning node: drop reasons, data funnel, and no LLM spend on dropped listings."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, patch

from src.agents.cleaning import agent as cleaning
from src.core.state import AgentState, RawListing


def raw(listing_id: str, location: str | None, price: str | None = "1,500,000 SAR", area: str | None = "250 sqm",
        url: str | None = None, property_type: str = "villa") -> RawListing:
    return RawListing(
        listing_id=listing_id, source_url=url or f"https://aqar.sa/listing/{listing_id.lower()}-1001",
        raw_title="Villa", raw_price=price, raw_area=area, raw_location=location, raw_property_type=property_type,
    )


MESSY = [
    raw("OK-1", "Al Nakheel, North Riyadh"),
    raw("OK-2", "Al_Malqa"),
    raw("NOURL", "Olaya", url="https://aqar.sa/search?q=villa"),
    raw("NOPRICE", "Olaya", price=None),
    raw("NOAREA", "Olaya", area=None),
    raw("NODIST", "Jeddah Corniche"),
    raw("OUT-1", "KAFD"),
    raw("BADTYPE", "Olaya", property_type="spaceship"),  # unrecognised → LLM type is used
]


async def _clean(listings: list[RawListing], districts: list[str], semantic: dict[str, Any] | None = None) -> tuple[dict[str, Any], AsyncMock]:
    semantic_pass = AsyncMock(return_value=semantic or {})
    with patch.object(cleaning, "_semantic_pass", new=semantic_pass):
        result = await cleaning.cleaning_node(AgentState(run_id="r", raw_listings=listings, districts=districts))
    return result, semantic_pass


async def test_every_drop_reason_is_counted() -> None:
    semantic = {"BADTYPE": {"inferred_property_type": "castle"}}  # not a valid property type
    result, _ = await _clean(MESSY, ["Al_Nakheel", "Al_Malqa", "Olaya"], semantic)
    assert sorted(listing.listing_id for listing in result["cleaned_listings"]) == ["OK-1", "OK-2"]
    assert {listing.district for listing in result["cleaned_listings"]} == {"Al_Nakheel", "Al_Malqa"}
    assert result["data_funnel"] == {
        "found": 8, "valid": 2, "dropped": 6,
        "dropped_by_reason": {
            "non_listing_url": 1, "missing_price": 1, "missing_area": 1,
            "implausible_area": 0, "implausible_price_per_sqm": 0,
            "unknown_district": 1, "out_of_scope": 1, "failed_validation": 1,
        },
        "flagged_outliers": 0,
    }


async def test_llm_only_sees_listings_that_passed_pre_checks() -> None:
    _, semantic_pass = await _clean(MESSY, ["Olaya"])
    sent_ids = [listing.listing_id for listing in semantic_pass.call_args.args[0]]
    assert sent_ids == ["OK-1", "OK-2", "NODIST", "OUT-1", "BADTYPE"]


async def test_semantic_district_rescues_unmapped_location_only_if_canonical() -> None:
    listings = [raw("A", "North Riyadh"), raw("B", "North Riyadh")]
    semantic = {"A": {"inferred_district": "An Nakheel"}, "B": {"inferred_district": "Hittin"}}
    result, _ = await _clean(listings, ["Al_Nakheel"], semantic)
    assert [listing.listing_id for listing in result["cleaned_listings"]] == ["A"]
    assert result["data_funnel"]["dropped_by_reason"]["unknown_district"] == 1


async def test_no_survivors_means_no_llm_call() -> None:
    listings = [raw("P", "Olaya", price=None), raw("Q", "Olaya", area="")]
    with patch("litellm.acompletion", new=AsyncMock()) as llm:
        result = await cleaning.cleaning_node(AgentState(run_id="r", raw_listings=listings, districts=["Olaya"]))
    llm.assert_not_awaited()
    assert result["cleaned_listings"] == []
    assert result["data_funnel"]["dropped_by_reason"]["missing_price"] == 1
    assert result["data_funnel"]["dropped_by_reason"]["missing_area"] == 1


async def test_empty_sourcing_still_records_a_funnel() -> None:
    result = await cleaning.cleaning_node(AgentState(run_id="r", raw_listings=[]))
    assert result["data_funnel"]["found"] == 0 and result["data_funnel"]["valid"] == 0
