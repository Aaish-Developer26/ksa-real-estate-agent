"""Sourcing honours the run's districts and per-district cap; listing ids are never URLs."""

from __future__ import annotations

from collections import Counter
from unittest.mock import AsyncMock, patch

import pytest

from src.agents.sourcing import agent as sourcing
from src.core.districts import ANALYZE_FALLBACK_DISTRICTS, canonical_district
from src.core.state import AgentState, RawListing


async def test_demo_run_only_returns_selected_districts_capped() -> None:
    result = await sourcing.sourcing_node(
        AgentState(run_id="r", use_mock_data=True, districts=["Olaya", "KAFD"], max_listings_per_district=3)
    )
    counts = Counter(canonical_district(listing.raw_location) for listing in result["raw_listings"])
    assert counts == {"Olaya": 3, "KAFD": 3}


async def test_demo_run_without_districts_uses_analyze_fallback() -> None:
    result = await sourcing.sourcing_node(AgentState(run_id="r", use_mock_data=True, max_listings_per_district=50))
    districts = {canonical_district(listing.raw_location) for listing in result["raw_listings"]}
    assert districts == set(ANALYZE_FALLBACK_DISTRICTS)


async def test_live_prompt_names_only_selected_districts_and_cap() -> None:
    loop = AsyncMock(return_value="[]")
    with patch.object(sourcing, "_run_tool_call_loop", new=loop):
        await sourcing.sourcing_node(
            AgentState(run_id="r", use_mock_data=False, districts=["Al_Shifa"], max_listings_per_district=4)
        )
    prompt = loop.call_args.args[0][-1]["content"]
    assert "Al Shifa" in prompt and "up to 4 listings" in prompt
    assert "Al_Shifa" not in prompt  # display name, never the internal id
    assert "Olaya" not in prompt and "KAFD" not in prompt
    system = loop.call_args.args[0][0]["content"]
    assert "Al_Malqa" not in system  # no hardcoded district list in the system prompt


async def test_live_results_are_capped_per_district() -> None:
    items = [
        {"listing_id": f"L{i}", "source_url": f"https://aqar.sa/listing/{i}", "raw_location": "Olaya"} for i in range(6)
    ] + [{"listing_id": "X", "source_url": "https://aqar.sa/listing/99", "raw_location": "Somewhere"}]
    import json

    with patch.object(sourcing, "_run_tool_call_loop", new=AsyncMock(return_value=json.dumps(items))):
        result = await sourcing.sourcing_node(
            AgentState(run_id="r", use_mock_data=False, districts=["Olaya"], max_listings_per_district=2)
        )
    ids = [listing.listing_id for listing in result["raw_listings"]]
    assert ids == ["L0", "L1", "X"]  # unmapped kept so cleaning drops it as unknown_district


def test_cap_per_district_with_scope_filters_others() -> None:
    listings = [RawListing(listing_id=str(i), raw_location=loc) for i, loc in enumerate(["Olaya", "KAFD", "Olaya", "Mars"])]
    kept = sourcing.cap_per_district(listings, 1, scope=["Olaya"])
    assert [listing.listing_id for listing in kept] == ["0"]


@pytest.mark.parametrize(
    ("listing_id", "url", "expected"),
    [
        ("RYD-0001", "https://aqar.sa/listing/ryd-0001", "RYD-0001"),
        ("https://sa.aqar.fm/فلل-للبيع/الرياض/6182933", None, "SA-6182933"),
        (None, "https://www.bayut.sa/en/property/details-8123456.html", "BAYUT-details-8123456"),
        ("https://aqar.sa/listing/abc", "https://aqar.sa/listing/abc", None),  # no digit → hash
        (None, None, None),
    ],
)
def test_derive_listing_id(listing_id: str | None, url: str | None, expected: str | None) -> None:
    derived = sourcing.derive_listing_id(listing_id, url)
    if expected is None and (listing_id or url):
        assert derived is not None and derived.startswith("AQAR-") and len(derived) == len("AQAR-") + 10
    else:
        assert derived == expected
    assert derived is None or "://" not in derived


def test_parsed_live_listings_get_real_ids() -> None:
    content = '[{"listing_id": "https://aqar.sa/listing/7788", "source_url": "https://aqar.sa/listing/7788"}]'
    [listing] = sourcing._parse_raw_listings(content)
    assert listing.listing_id == "AQAR-7788"
    assert listing.source_url == "https://aqar.sa/listing/7788"
