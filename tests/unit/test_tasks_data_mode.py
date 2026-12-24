"""The Celery task carries use_mock_data into graph state and every persisted row."""

from __future__ import annotations

from collections.abc import AsyncIterator
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.core.state import CleanedListing
from src.workers.tasks import _run_pipeline_async

CLEANED = CleanedListing(
    listing_id="RYD-1", source_url="https://aqar.sa/1", title_en="Villa", price_sar=1_000_000.0,
    area_sqm=100.0, price_per_sqm=10_000.0, district="Olaya", property_type="villa", rera_number=None,
    is_waqf=False, is_foreign_ownership_restricted=False, normalized_at="2026-11-04T09:00:00+00:00",
)


class FakeGraph:
    def __init__(self, final: dict[str, Any] | None = None) -> None:
        self.initial_state: Any = None
        self.final = final

    async def astream(self, state: Any, config: Any = None, stream_mode: str = "tasks") -> AsyncIterator[dict[str, Any]]:
        self.initial_state = state
        yield {"name": "report_node", "input": state}
        yield {"name": "report_node", "error": None, "result": {"current_phase": "complete"}}

    def get_state(self, config: Any) -> Any:
        if self.final is not None:
            return SimpleNamespace(values=self.final)
        return SimpleNamespace(values={
            "current_phase": "complete", "investment_report": "REPORT",
            "raw_listings": [], "cleaned_listings": [CLEANED], "compliance_flags": [],
        })


class RecordingEvents:
    def __init__(self) -> None:
        self.events: list[tuple[str, str, dict[str, Any]]] = []

    async def append_event(self, run_id: str, node: str, status: str, message: Any = None, payload: Any = None) -> int:
        self.events.append((node, status, payload or {}))
        return len(self.events)


@pytest.mark.parametrize("use_mock_data", [True, False])
async def test_mode_reaches_state_run_row_events_and_inserts(use_mock_data: bool) -> None:
    graph, events = FakeGraph(), RecordingEvents()
    listings, runs = MagicMock(), MagicMock()
    listings.insert_cleaned_listings = AsyncMock(return_value=1)
    listings.insert_price_history = AsyncMock()
    runs.mark_running, runs.finish_run = AsyncMock(), AsyncMock()
    with (
        patch("src.core.database.initialize_pool", new=AsyncMock()),
        patch("src.core.database.close_pool", new=AsyncMock()),
        patch("src.graph.builder.build_graph", return_value=graph),
        patch("src.mcp_servers.postgres_server.repository.ListingRepository", return_value=listings),
        patch("src.mcp_servers.postgres_server.run_repository.RunRepository", return_value=runs),
        patch("src.workers.run_events.RunEventRepository", return_value=events),
    ):
        result = await _run_pipeline_async("run-1", ["Olaya"], 10, use_mock_data)

    assert result["status"] == "complete"
    assert graph.initial_state.use_mock_data is use_mock_data
    runs.mark_running.assert_awaited_once_with("run-1", use_mock_data)
    assert listings.insert_cleaned_listings.call_args.kwargs["is_mock"] is use_mock_data
    assert listings.insert_price_history.call_args.kwargs["is_mock"] is use_mock_data
    assert events.events[0][:2] == ("run", "started")
    assert events.events[0][2]["mode"] == ("demo" if use_mock_data else "live")



async def _run_with(graph: FakeGraph) -> tuple[dict[str, Any], MagicMock, RecordingEvents]:
    events = RecordingEvents()
    listings, runs = MagicMock(), MagicMock()
    listings.insert_cleaned_listings = AsyncMock(return_value=0)
    listings.insert_raw_listings = AsyncMock(return_value=0)
    listings.insert_price_history = AsyncMock()
    runs.mark_running, runs.finish_run = AsyncMock(), AsyncMock()
    with (
        patch("src.core.database.initialize_pool", new=AsyncMock()),
        patch("src.core.database.close_pool", new=AsyncMock()),
        patch("src.graph.builder.build_graph", return_value=graph),
        patch("src.mcp_servers.postgres_server.repository.ListingRepository", return_value=listings),
        patch("src.mcp_servers.postgres_server.run_repository.RunRepository", return_value=runs),
        patch("src.workers.run_events.RunEventRepository", return_value=events),
    ):
        result = await _run_pipeline_async("run-1", ["Olaya", "KAFD"], 7, True)
    return result, runs, events


async def test_run_parameters_reach_graph_state() -> None:
    graph = FakeGraph()
    await _run_with(graph)
    assert graph.initial_state.districts == ["Olaya", "KAFD"]
    assert graph.initial_state.max_listings_per_district == 7


async def test_no_usable_listings_ends_completed_no_data_with_funnel() -> None:
    funnel = {"found": 4, "valid": 0, "dropped": 4, "dropped_by_reason": {"missing_area": 4}}
    graph = FakeGraph(final={
        "current_phase": "no_data", "investment_report": "NO USABLE LISTINGS", "data_funnel": funnel,
        "raw_listings": [], "cleaned_listings": [], "compliance_flags": [],
    })
    result, runs, events = await _run_with(graph)
    assert result["status"] == "complete_no_data"
    status, report, total, stored_funnel = runs.finish_run.call_args.args[1:]
    assert (status, total, stored_funnel) == ("completed_no_data", 0, funnel)
    terminal = events.events[-1]
    assert terminal[:2] == ("run", "completed")
    assert terminal[2]["outcome"] == "no_data" and terminal[2]["funnel"] == funnel
