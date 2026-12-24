"""Real graph: a run with no usable listings ends in no_data_node without any LLM call."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

from src.core.state import AgentState, RawListing
from src.graph.builder import build_graph
from src.graph.router import route_after_cleaning, route_after_sourcing


def test_routing_for_empty_results() -> None:
    assert route_after_sourcing(AgentState(current_phase="sourcing_complete")) == "cleaning_agent"
    assert route_after_cleaning(AgentState(current_phase="cleaning_complete")) == "no_data_node"
    assert route_after_cleaning(AgentState(current_phase="cleaning_failed")) == "error_node"


async def test_unusable_listings_skip_analyst_risk_and_report() -> None:
    unusable = [
        RawListing(listing_id="A", source_url="https://aqar.sa/listing/1", raw_price=None,
                   raw_area="200 sqm", raw_location="Olaya"),
        RawListing(listing_id="B", source_url="https://aqar.sa/listing/2", raw_price="1,000,000",
                   raw_area=None, raw_location="Olaya"),
    ]
    graph = build_graph()
    visited: list[str] = []
    with (
        patch("src.agents.sourcing.agent._load_mock_raw_listings", return_value=unusable),
        patch("litellm.acompletion", new=AsyncMock()) as llm,
    ):
        async for chunk in graph.astream(
            AgentState(run_id="r", use_mock_data=True, districts=["Olaya"]),
            config={"configurable": {"thread_id": "no-data-test"}},
            stream_mode="tasks",
        ):
            if "input" in chunk:
                visited.append(chunk["name"])
    final = graph.get_state({"configurable": {"thread_id": "no-data-test"}}).values

    llm.assert_not_awaited()
    assert visited == ["sourcing_agent", "cleaning_agent", "no_data_node"]
    assert final["current_phase"] == "no_data"
    assert final["data_funnel"]["dropped_by_reason"]["missing_price"] == 1
    assert final["data_funnel"]["dropped_by_reason"]["missing_area"] == 1
    assert "NO USABLE LISTINGS" in final["investment_report"]


async def test_live_run_with_no_usable_search_results_ends_no_data_with_reason() -> None:
    """Searches return only portal index pages: completed_no_data, sourcing reason in the report, no LLM."""
    index_pages = [
        {"url": "https://www.bayut.sa/en/for-sale/villas/riyadh/north-riyadh/al-olaya/page-2/", "title": "Villas", "snippet": "450+"},
        {"url": "https://sa.aqar.fm/en/villa-for-sale/riyadh/170", "title": "Villas for sale - Page 170", "snippet": "SAR 2,000,000 300m²"},
    ]
    graph = build_graph()
    config = {"configurable": {"thread_id": "live-no-data-test"}}
    visited: list[str] = []
    with (
        patch("src.mcp_servers.search_server.server._brave_search", new=AsyncMock(return_value=index_pages)),
        patch("litellm.acompletion", new=AsyncMock()) as llm,
    ):
        async for chunk in graph.astream(
            AgentState(run_id="r", use_mock_data=False, districts=["Olaya"], max_listings_per_district=5),
            config=config,  # type: ignore[arg-type]
            stream_mode="tasks",
        ):
            if "input" in chunk:
                visited.append(chunk["name"])
    final = graph.get_state(config).values  # type: ignore[arg-type]

    llm.assert_not_awaited()
    assert visited == ["sourcing_agent", "cleaning_agent", "no_data_node"]
    assert final["current_phase"] == "no_data"
    report = final["sourcing_report"]
    assert report["outcome"] == "no_usable_listings" and report["queries_used"] == 8
    assert report["dropped"]["not_single_listing"] == 16
    assert "Reason: searches returned 16 results, but none was a single listing" in final["investment_report"]
