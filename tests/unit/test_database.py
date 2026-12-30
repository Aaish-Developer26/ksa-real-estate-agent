"""Unit tests for the database connection pool and repository, fully mocked."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

import src.core.database as database_module
from src.core.exceptions import DataLayerError
from src.mcp_servers.postgres_server.repository import ListingRepository


class _AsyncContextManagerMock:
    """A minimal async context manager that yields a fixed value."""

    def __init__(self, return_value: Any) -> None:
        self._return_value = return_value

    async def __aenter__(self) -> Any:
        return self._return_value

    async def __aexit__(self, *_args: Any) -> bool:
        return False


def test_get_pool_raises_when_not_initialized(monkeypatch: pytest.MonkeyPatch) -> None:
    """get_pool() raises DataLayerError when the pool has not been initialized."""
    monkeypatch.setattr(database_module, "_pool", None)
    with pytest.raises(DataLayerError, match="Connection pool not initialized"):
        database_module.get_pool()


@pytest.mark.asyncio
async def test_health_check_returns_unhealthy_on_error() -> None:
    """health_check() returns a status="unhealthy" dict when get_pool() raises."""
    with patch.object(
        database_module, "get_pool", side_effect=DataLayerError("pool not ready")
    ):
        result = await database_module.health_check()
    assert result["status"] == "unhealthy"
    assert "error" in result


@pytest.mark.asyncio
async def test_repository_insert_raw_listings_returns_count() -> None:
    """insert_raw_listings() returns an int reflecting the number of inserted rows."""
    mock_conn = AsyncMock()
    mock_conn.fetchval = AsyncMock(side_effect=[0, 3])
    mock_conn.executemany = AsyncMock(return_value=None)
    mock_conn.transaction = MagicMock(return_value=_AsyncContextManagerMock(None))

    mock_pool = MagicMock()
    mock_pool.acquire = MagicMock(return_value=_AsyncContextManagerMock(mock_conn))

    repository = ListingRepository()
    listings = [
        {"listing_id": "RYD-0001", "raw_title": "Villa in Olaya"},
        {"listing_id": "RYD-0002", "raw_title": "Apartment in Al_Malqa"},
        {"listing_id": "RYD-0003", "raw_title": "Land in KAFD"},
    ]

    with patch(
        "src.mcp_servers.postgres_server.repository.get_pool", return_value=mock_pool
    ):
        result = await repository.insert_raw_listings(listings, "run-001")

    assert isinstance(result, int)
    assert result == 3


@pytest.mark.asyncio
async def test_repository_get_price_benchmarks_empty_result() -> None:
    """get_price_benchmarks() returns an empty dict when no rows match."""
    mock_pool = MagicMock()
    mock_pool.fetch = AsyncMock(return_value=[])

    repository = ListingRepository()
    with patch(
        "src.mcp_servers.postgres_server.analytics_repository.get_pool", return_value=mock_pool
    ):
        result = await repository.get_price_benchmarks(["Olaya"])

    assert result == {}
