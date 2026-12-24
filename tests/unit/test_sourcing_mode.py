"""Sourcing agent: demo vs live comes from graph state, never from APP_ENV."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from src.agents.sourcing import agent as sourcing
from src.core.config import get_settings
from src.core.state import AgentState


@pytest.mark.parametrize("app_env", ["development", "production"])
async def test_demo_run_uses_mock_dataset_whatever_app_env(monkeypatch: pytest.MonkeyPatch, app_env: str) -> None:
    monkeypatch.setenv("APP_ENV", app_env)
    with patch.object(sourcing, "_run_tool_call_loop", new=AsyncMock()) as live_loop:
        result = await sourcing.sourcing_node(AgentState(run_id="r", use_mock_data=True))
    assert result["current_phase"] == "sourcing_complete"
    assert len(result["raw_listings"]) > 0
    live_loop.assert_not_called()


@pytest.mark.parametrize("app_env", ["development", "production"])
async def test_live_run_searches_live_whatever_app_env(monkeypatch: pytest.MonkeyPatch, app_env: str) -> None:
    monkeypatch.setenv("APP_ENV", app_env)
    with patch.object(sourcing, "_run_tool_call_loop", new=AsyncMock(return_value="[]")) as live_loop:
        result = await sourcing.sourcing_node(AgentState(run_id="r", use_mock_data=False))
    live_loop.assert_awaited_once()
    assert result["current_phase"] == "sourcing_complete"


async def test_live_run_without_brave_key_fails_cleanly(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "brave_search_api_key", None)
    with patch.object(sourcing, "_run_tool_call_loop", new=AsyncMock()) as live_loop:
        result = await sourcing.sourcing_node(AgentState(run_id="r", use_mock_data=False))
    live_loop.assert_not_called()
    assert result["current_phase"] == "sourcing_failed"
    assert result["errors"][0]["error"] == "Live sourcing needs BRAVE_SEARCH_API_KEY"


async def test_search_tool_always_calls_brave_even_in_development(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "development")
    brave = AsyncMock(return_value=[{"title": "t", "url": "u", "snippet": "s"}])
    with patch("src.mcp_servers.search_server.server._brave_search", new=brave):
        out = await sourcing._execute_search_tool("search_real_estate", {"query": "villa Olaya"})
    brave.assert_awaited_once_with("villa Olaya", 10)
    assert '"title": "t"' in out


async def test_unknown_search_tool_returns_empty_list() -> None:
    assert await sourcing._execute_search_tool("drop_tables", {}) == "[]"
