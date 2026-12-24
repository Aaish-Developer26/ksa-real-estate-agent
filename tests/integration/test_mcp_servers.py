"""Integration tests for MCP server tool registration and dispatch logic.

All tests use mocked repositories/HTTP clients — no live DB or network calls.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import patch

import pytest

from src.mcp_servers.postgres_server.server import call_tool as postgres_call_tool
from src.mcp_servers.postgres_server.server import list_tools as postgres_list_tools
from src.mcp_servers.search_server.server import call_tool as search_call_tool
from src.mcp_servers.search_server.server import list_tools as search_list_tools


class _FakeResponse:
    """A minimal stand-in for an httpx.Response."""

    def __init__(self, status_code: int = 200, payload: dict[str, Any] | None = None) -> None:
        self.status_code = status_code
        self._payload = payload or {"web": {"results": []}}

    def json(self) -> dict[str, Any]:
        return self._payload


class _FakeAsyncClient:
    """A minimal stand-in for httpx.AsyncClient that records the last request."""

    last_params: dict[str, Any] | None = None

    async def __aenter__(self) -> "_FakeAsyncClient":
        return self

    async def __aexit__(self, *_args: Any) -> bool:
        return False

    async def get(
        self, url: str, headers: dict[str, str] | None = None,
        params: dict[str, Any] | None = None, timeout: float | None = None,
    ) -> _FakeResponse:
        _FakeAsyncClient.last_params = params
        return _FakeResponse()


@pytest.mark.asyncio
async def test_postgres_server_lists_8_tools() -> None:
    """The postgres MCP server exposes exactly the 8 expected tools."""
    tools = await postgres_list_tools()
    assert len(tools) == 8
    names = {tool.name for tool in tools}
    assert names == {
        "load_mock_data",
        "create_analysis_run",
        "update_analysis_run",
        "insert_raw_listings",
        "insert_cleaned_listings",
        "insert_compliance_flags",
        "get_listings_by_district",
        "get_price_benchmarks",
    }


@pytest.mark.asyncio
async def test_postgres_server_unknown_tool_returns_error() -> None:
    """Calling an unregistered tool name returns an error TextContent payload."""
    result = await postgres_call_tool("nonexistent_tool", {})
    assert len(result) == 1
    assert "error" in result[0].text


@pytest.mark.asyncio
async def test_search_server_lists_2_tools() -> None:
    """The search MCP server exposes exactly the 2 expected tools."""
    tools = await search_list_tools()
    assert len(tools) == 2
    names = {tool.name for tool in tools}
    assert names == {"search_real_estate", "search_market_news"}


@pytest.mark.asyncio
async def test_search_enhances_query_with_riyadh_context() -> None:
    """search_real_estate appends Riyadh context to the outgoing query."""
    with patch(
        "src.mcp_servers.search_server.server.httpx.AsyncClient",
        return_value=_FakeAsyncClient(),
    ):
        await search_call_tool("search_real_estate", {"query": "villa 4 bedrooms"})

    assert _FakeAsyncClient.last_params is not None
    assert "Riyadh" in _FakeAsyncClient.last_params["q"]
    assert "villa 4 bedrooms" in _FakeAsyncClient.last_params["q"]
