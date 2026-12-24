"""Sourcing honours the run's districts and per-district cap; listing ids are never URLs."""

from __future__ import annotations

from collections import Counter
from unittest.mock import AsyncMock, patch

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


async def test_live_queries_name_only_selected_districts_by_display_name() -> None:
    brave = AsyncMock(return_value=[])
    with patch("src.mcp_servers.search_server.server._brave_search", new=brave):
        await sourcing.sourcing_node(
            AgentState(run_id="r", use_mock_data=False, districts=["Al_Shifa"], max_listings_per_district=4)
        )
    queries = [call.args[0] for call in brave.await_args_list]
    assert queries and all('"Al Shifa"' in query for query in queries)
    assert not any("Al_Shifa" in query or "Olaya" in query or "KAFD" in query for query in queries)


async def test_live_results_are_capped_per_district() -> None:
    hits = [
        {
            "url": f"https://www.bayut.sa/en/property/details-{1000000 + i}.html",
            "title": f"Villa in Al Olaya, North Riyadh at 3,000,000 - 1 Photos - {1000000 + i}",
            "snippet": "300 sqm villa for sale",
        }
        for i in range(6)
    ]
    with patch("src.mcp_servers.search_server.server._brave_search", new=AsyncMock(return_value=hits)):
        result = await sourcing.sourcing_node(
            AgentState(run_id="r", use_mock_data=False, districts=["Olaya"], max_listings_per_district=2)
        )
    ids = [listing.listing_id for listing in result["raw_listings"]]
    assert ids == ["BAYUT-1000000", "BAYUT-1000001"]


def test_cap_per_district_with_scope_filters_others() -> None:
    listings = [RawListing(listing_id=str(i), raw_location=loc) for i, loc in enumerate(["Olaya", "KAFD", "Olaya", "Mars"])]
    kept = sourcing.cap_per_district(listings, 1, scope=["Olaya"])
    assert [listing.listing_id for listing in kept] == ["0"]
