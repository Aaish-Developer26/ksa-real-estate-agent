"""Integration tests for the full LangGraph pipeline wiring.

All LLM calls and MCP tool calls are exercised indirectly via mocked
agent nodes — these tests verify graph wiring and routing only.
"""

from __future__ import annotations

import pytest

from src.core.state import AgentState, RawListing
from src.graph.builder import build_graph


@pytest.mark.asyncio
async def test_graph_compiles_without_error() -> None:
    graph = build_graph()
    assert graph is not None


@pytest.mark.asyncio
async def test_graph_has_correct_nodes() -> None:
    graph = build_graph()
    node_names = set(graph.nodes.keys())
    expected = {
        "sourcing_agent",
        "cleaning_agent",
        "analyst_agent",
        "risk_agent",
        "report_node",
        "error_node",
    }
    assert expected.issubset(node_names)


@pytest.mark.asyncio
async def test_router_routes_to_error_on_no_listings() -> None:
    from src.graph.router import route_after_sourcing

    state = AgentState(current_phase="sourcing_failed")
    assert route_after_sourcing(state) == "error_node"


@pytest.mark.asyncio
async def test_router_routes_to_cleaning_with_listings() -> None:
    from src.graph.router import route_after_sourcing

    state = AgentState(
        raw_listings=[RawListing(listing_id="L1")],
        current_phase="sourcing_complete",
    )
    assert route_after_sourcing(state) == "cleaning_agent"


@pytest.mark.asyncio
async def test_error_node_returns_failed_phase() -> None:
    from src.graph.builder import error_node

    state = AgentState(
        current_phase="sourcing_failed",
        errors=[{"phase": "sourcing", "error": "test error"}],
    )
    result = await error_node(state)
    assert result["current_phase"] == "failed"
    assert "investment_report" in result


@pytest.mark.asyncio
async def test_report_node_assembles_report() -> None:
    from src.graph.builder import report_node

    state = AgentState(
        analysis_summary="Strong market in Olaya.",
        compliance_report="All clear.",
        district_benchmarks={"Olaya": 12000.0},
        undervalued_listing_ids=["L001", "L002"],
        cleaned_listings=[],
    )
    result = await report_node(state)
    assert result["current_phase"] == "complete"
    assert "RIYADH" in result["investment_report"]
    assert "Olaya" in result["investment_report"]
