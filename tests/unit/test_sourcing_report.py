"""Phase 6E.3b: live sourcing builds listings from search snippets, in code.

A fake search (no network) drives ``sourcing_node``. Covers the over-fetch
loop (stops at the cap and at the query budget), dedupe, failures, zero
results and the report contents.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from src.agents.sourcing import agent as sourcing
from src.agents.sourcing.live import plan_queries
from src.agents.sourcing.report import REASON_NO_RESULTS, SourcingReport
from src.core import llm
from src.core.config import get_settings
from src.core.exceptions import MCPServerError
from src.core.state import AgentState
from src.graph.report import build_no_data_report, no_data_reason

BRAVE = "src.mcp_servers.search_server.server._brave_search"


def bayut(listing_id: int, district: str = "Olaya", price: int = 3_800_000, area: int = 340) -> dict[str, str]:
    """A Bayut single-listing result shaped like the real ones."""
    return {
        "url": f"https://www.bayut.sa/en/property/details-{listing_id}.html",
        "title": f"Villa in {district}, North Riyadh at {price:,} - 9 Photos - {listing_id} | Bayut KSA",
        "snippet": f"4 bed 5 bath, {area} sqm villa for sale in {district}, North Riyadh for <strong>{price:,} SAR</strong>",
    }


INDEX_PAGE = {"url": "https://www.bayut.sa/en/for-sale/villas/riyadh/north-riyadh/al-olaya/page-2/", "title": "Villas", "snippet": "450+ villas"}


class FakeSearch:
    """Returns scripted results per call (cycling the last), recording every query."""

    def __init__(self, *responses: list[dict[str, str]] | Exception) -> None:
        self.responses = list(responses) or [[]]
        self.queries: list[str] = []

    async def __call__(self, query: str, count: int) -> list[dict[str, str]]:
        self.queries.append(query)
        response = self.responses[min(len(self.queries), len(self.responses)) - 1]
        if isinstance(response, Exception):
            raise response
        return response


async def run(search: FakeSearch, districts: list[str] | None = None, cap: int = 2) -> dict[str, Any]:
    state = AgentState(run_id="r", use_mock_data=False, districts=districts or ["Olaya"], max_listings_per_district=cap)
    with patch(BRAVE, new=search):
        return await sourcing.sourcing_node(state)


@pytest.fixture
def budget(monkeypatch: pytest.MonkeyPatch) -> Callable[[int], None]:
    def _set(value: int) -> None:
        monkeypatch.setattr(get_settings(), "max_search_queries_per_district", value)

    return _set


async def test_normal_run_builds_listings_in_code_with_sources() -> None:
    result = await run(FakeSearch([bayut(88100288), bayut(88100289, price=2_900_000, area=660), INDEX_PAGE]))

    assert result["current_phase"] == "sourcing_complete"
    first = result["raw_listings"][0]
    assert first.listing_id == "BAYUT-88100288"
    assert first.source_url == "https://www.bayut.sa/en/property/details-88100288.html"
    assert (first.raw_price, first.price_source) == ("3800000 SAR", "title")
    assert (first.raw_area, first.area_source) == ("340 m²", "snippet")
    assert (first.portal, first.raw_location, first.raw_property_type) == ("bayut", "Olaya", "villa")
    assert "<strong>" not in (first.raw_description or "")

    report = result["sourcing_report"]
    assert report["outcome"] == "ok" and report["items_kept"] == 2 and report["llm_calls"] == 0
    assert report["portals"]["bayut"] == {"results": 3, "single_listings": 2, "with_price": 2, "with_area": 2, "with_both": 2, "kept": 2}
    assert report["dropped"]["not_single_listing"] == 1
    assert report["queries_used"] == 1 and report["query_budget"] == 8
    assert report["queries"][0] == {"district": "Olaya", "query": 'site:bayut.sa "Olaya" Riyadh apartment for sale',
                                    "results": 3, "single_listings": 2, "kept": 2, "error": None}


async def test_sourcing_makes_no_llm_call() -> None:
    fake_llm = AsyncMock()
    with patch.object(llm, "acompletion", new=fake_llm):
        await run(FakeSearch([bayut(1000001), bayut(1000002)]))
    fake_llm.assert_not_called()


async def test_over_fetch_stops_at_cap() -> None:
    search = FakeSearch([bayut(1000000 + i) for i in range(20)])
    result = await run(search, cap=5)

    assert len(result["raw_listings"]) == 5
    assert len(search.queries) == 1  # cap reached after the first query
    assert result["sourcing_report"]["dropped"]["over_cap"] == 15


async def test_over_fetch_keeps_searching_until_cap_then_stops() -> None:
    search = FakeSearch([bayut(1000001)], [INDEX_PAGE], [bayut(1000002), bayut(1000003)])
    result = await run(search, cap=3)

    assert len(result["raw_listings"]) == 3
    assert len(search.queries) == 3
    assert [q["kept"] for q in result["sourcing_report"]["queries"]] == [1, 0, 2]


async def test_over_fetch_stops_at_budget_and_explains_empty_result(budget: Callable[[int], None]) -> None:
    budget(3)
    search = FakeSearch([INDEX_PAGE])
    result = await run(search, cap=5)

    assert len(search.queries) == 3
    report = result["sourcing_report"]
    assert report["queries_used"] == 3 and report["query_budget"] == 3
    assert result["raw_listings"] == []
    assert report["outcome"] == "no_usable_listings"
    assert "none was a single listing with price, area and a selected district" in report["reason"]
    assert "not_single_listing 3" in report["reason"]


async def test_budget_is_per_district(budget: Callable[[int], None]) -> None:
    budget(2)
    search = FakeSearch([])
    result = await run(search, districts=["Olaya", "Al_Malqa"])

    assert len(search.queries) == 4
    assert result["sourcing_report"]["query_budget"] == 4
    assert search.queries[2] == 'site:bayut.sa "Al Malqa" Riyadh apartment for sale'  # display name, not "Al_Malqa"


async def test_same_listing_from_two_queries_is_kept_once() -> None:
    search = FakeSearch([bayut(88100288)], [bayut(88100288), bayut(88100290)])
    result = await run(search, cap=2)

    assert [listing.listing_id for listing in result["raw_listings"]] == ["BAYUT-88100288", "BAYUT-88100290"]
    report = result["sourcing_report"]
    assert report["dropped"]["duplicate"] == 1
    assert report["portals"]["bayut"]["single_listings"] == 2  # duplicates are not recounted


async def test_listing_outside_the_run_is_dropped_as_out_of_scope() -> None:
    result = await run(FakeSearch([bayut(1000001, district="Al Malqa")]), cap=1)
    assert result["raw_listings"] == []
    assert result["sourcing_report"]["dropped"]["out_of_scope"] >= 1


async def test_listing_in_another_selected_district_counts_for_that_district() -> None:
    search = FakeSearch([bayut(1000001, district="Al Malqa"), bayut(1000002)])
    result = await run(search, districts=["Olaya", "Al_Malqa"], cap=1)
    assert {listing.raw_location for listing in result["raw_listings"]} == {"Al Malqa", "Olaya"}
    assert len(search.queries) == 1  # both districts filled by the first query


async def test_sqft_only_and_missing_price_are_counted_as_drops() -> None:
    sqft = {**bayut(1000003), "snippet": "Studio, 109 sqft apartment for sale in Olaya"}
    no_price = {**bayut(1000004), "title": "Villa in Olaya, North Riyadh - 9 Photos | Bayut KSA", "snippet": "340 sqm villa"}
    result = await run(FakeSearch([sqft, no_price, bayut(1000005)]), cap=1)

    dropped = result["sourcing_report"]["dropped"]
    assert dropped["sqft_suspect"] == 1 and dropped["missing_price"] == 1
    assert result["sourcing_report"]["portals"]["bayut"]["with_both"] == 1


async def test_all_searches_failing_marks_sourcing_failed(budget: Callable[[int], None]) -> None:
    budget(2)
    result = await run(FakeSearch(MCPServerError("Brave Search request failed with HTTP 401")))

    assert result["current_phase"] == "sourcing_failed"
    message = result["errors"][0]["error"]
    assert message.startswith("All 2 searches failed") and "HTTP 401" in message
    report = result["sourcing_report"]
    assert report["outcome"] == "failed" and report["search_errors"] == 2


async def test_some_searches_failing_still_completes() -> None:
    result = await run(FakeSearch(MCPServerError("timeout"), [bayut(1000001), bayut(1000002)]))
    assert result["current_phase"] == "sourcing_complete"
    report = result["sourcing_report"]
    assert report["search_errors"] == 1 and report["first_error"] == "MCPServerError: timeout"
    assert report["items_kept"] == 2


async def test_zero_results_is_no_data_not_failure(budget: Callable[[int], None]) -> None:
    budget(2)
    result = await run(FakeSearch([]))

    assert result["current_phase"] == "sourcing_complete"
    assert result["raw_listings"] == []
    report = result["sourcing_report"]
    assert report["outcome"] == "no_results" and report["reason"] == REASON_NO_RESULTS
    assert report["search_errors"] == 0


def test_query_plan_covers_four_portals_and_two_types() -> None:
    queries = plan_queries("Al_Malqa", 8)
    assert len(queries) == 8 and all('"Al Malqa" Riyadh' in query for query in queries)
    assert [query.split()[0] for query in queries[::2]] == ["site:bayut.sa", "site:propertyfinder.sa", "site:sa.aqar.fm", "site:wasalt.sa"]
    assert {query.split()[-3] for query in queries} == {"apartment", "villa"}
    assert plan_queries("Olaya", 3) == plan_queries("Olaya", 8)[:3]


async def test_demo_run_reports_mock_source() -> None:
    result = await sourcing.sourcing_node(AgentState(run_id="r", use_mock_data=True, districts=["Olaya"], max_listings_per_district=2))
    report = result["sourcing_report"]
    assert report["mode"] == "demo" and report["outcome"] == "ok"
    assert report["items_kept"] == 2 and report["queries"] == []


def test_no_data_report_states_sourcing_reason() -> None:
    report = SourcingReport().finish(items_kept=0).to_payload()
    state = AgentState(run_id="r", districts=["Al_Malqa"], sourcing_report=report,
                       data_funnel={"found": 0, "valid": 0, "dropped": 0, "dropped_by_reason": {}})
    assert no_data_reason(state) == REASON_NO_RESULTS
    assert f"Reason: {REASON_NO_RESULTS}" in build_no_data_report(state)


def test_no_data_reason_defers_to_funnel_when_listings_were_found() -> None:
    state = AgentState(run_id="r", sourcing_report={"reason": "x"}, data_funnel={"found": 3})
    assert no_data_reason(state) is None
