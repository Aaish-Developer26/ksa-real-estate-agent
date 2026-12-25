"""Unit tests for AnalyticsRepository row mapping and error handling (mocked pool)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.core.exceptions import DataLayerError
from src.mcp_servers.postgres_server.analytics_repository import AnalyticsRepository

POOL_PATH = "src.mcp_servers.postgres_server.analytics_repository.get_pool"


def _pool(*fetch_results: list[Any]) -> MagicMock:
    pool = MagicMock()
    pool.fetch = AsyncMock(side_effect=list(fetch_results))
    return pool


async def test_get_kpis_empty_db_returns_zeros_and_nulls() -> None:
    row = {
        "total_listings": 0, "districts_covered": 0, "median_price_per_sqm": None,
        "undervalued_count": 0, "high_risk_flag_count": 0, "last_run_at": None,
    }
    with patch(POOL_PATH, return_value=_pool([row])):
        kpis = await AnalyticsRepository().get_kpis()
    assert kpis["total_listings"] == 0
    assert kpis["median_price_per_sqm"] is None


async def test_get_kpis_passes_threshold_and_severities() -> None:
    row = {
        "total_listings": 5, "districts_covered": 2, "median_price_per_sqm": 7100.5,
        "undervalued_count": 1, "high_risk_flag_count": 3,
        "last_run_at": datetime(2026, 11, 1, tzinfo=timezone.utc),
    }
    pool = _pool([row])
    with patch(POOL_PATH, return_value=pool):
        kpis = await AnalyticsRepository().get_kpis()
    assert kpis["median_price_per_sqm"] == 7100.5
    assert pool.fetch.call_args.args[1:] == (20.0, ["high", "critical"], False)


async def test_get_price_history_passes_bucket_days_district() -> None:
    pool = _pool([{"bucket": datetime(2026, 10, 1, tzinfo=timezone.utc),
                   "median_price_per_sqm": 9000.0, "sample_count": 3}])
    with patch(POOL_PATH, return_value=pool):
        points = await AnalyticsRepository().get_price_history("Olaya", 90, timedelta(days=1))
    assert "time_bucket" in pool.fetch.call_args.args[0]
    assert pool.fetch.call_args.args[1:] == (timedelta(days=1), 90, "Olaya", False)
    assert points[0]["sample_count"] == 3


async def test_get_scored_listings_empty_skips_page_query() -> None:
    pool = _pool([[0]])
    with patch(POOL_PATH, return_value=pool):
        page = await AnalyticsRepository().get_scored_listings(None, None, None, 50, 0)
    assert page == {"total": 0, "items": []}
    assert pool.fetch.await_count == 1


async def test_get_scored_listings_maps_decimals_and_flags_json() -> None:
    row = {
        "listing_id": "RYD-1", "run_id": "run-1", "title_en": "Villa", "source_url": None,
        "price_sar": Decimal("2000000.00"), "area_sqm": Decimal("300.00"),
        "price_per_sqm": Decimal("6666.67"), "district": "Olaya", "property_type": "villa",
        "rera_number": None, "is_waqf": True, "is_foreign_ownership_restricted": False,
        "district_median_price_per_sqm": 8000.0, "discount_pct": Decimal("16.67"),
        "normalized_at": None,
        "compliance_flags": '[{"flag_type": "waqf", "severity": "critical", "description": null}]',
    }
    pool = _pool([[1]], [row])
    with patch(POOL_PATH, return_value=pool):
        page = await AnalyticsRepository().get_scored_listings("Olaya", None, 10.0, 50, 0)
    item = page["items"][0]
    assert page["total"] == 1
    assert item["price_per_sqm"] == 6666.67
    assert item["discount_vs_district_median_pct"] == 16.67
    assert item["is_undervalued"] is False
    assert item["compliance_flags"][0]["severity"] == "critical"
    # district, type, min discount, is_mock, exclude_outliers, limit, offset
    assert pool.fetch.call_args.args[1:] == ("Olaya", None, 10.0, False, False, 50, 0)


async def test_query_failure_raises_data_layer_error() -> None:
    pool = MagicMock()
    pool.fetch = AsyncMock(side_effect=RuntimeError("connection reset"))
    with patch(POOL_PATH, return_value=pool), pytest.raises(DataLayerError):
        await AnalyticsRepository().get_districts()


async def test_uninitialized_pool_raises_data_layer_error() -> None:
    with patch(POOL_PATH, side_effect=DataLayerError("not initialized")), pytest.raises(
        DataLayerError, match="not initialized"
    ):
        await AnalyticsRepository().get_price_heatmap()


def _scored_row(**overrides: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "listing_id": "RYD-1", "run_id": "run-9", "title_en": "Villa", "source_url": None,
        "price_sar": Decimal("2000000.00"), "area_sqm": Decimal("300.00"),
        "price_per_sqm": Decimal("6666.67"), "district": "Olaya", "property_type": "villa",
        "rera_number": "RERA-1", "is_waqf": False, "is_foreign_ownership_restricted": False,
        "district_median_price_per_sqm": 9000.0, "discount_pct": Decimal("25.93"),
        "normalized_at": datetime(2026, 11, 1, tzinfo=timezone.utc),
    }
    row.update(overrides)
    return row


async def test_get_grouped_price_history_empty() -> None:
    with patch(POOL_PATH, return_value=_pool([])):
        result = await AnalyticsRepository().get_grouped_price_history(None, 90, timedelta(days=1))
    assert result == []


async def test_get_grouped_price_history_groups_rows_by_district() -> None:
    day1 = datetime(2026, 10, 1, tzinfo=timezone.utc)
    day2 = datetime(2026, 10, 2, tzinfo=timezone.utc)
    rows = [
        {"district": "KAFD", "bucket": day1, "median_price_per_sqm": 14000.0, "sample_count": 3},
        {"district": "KAFD", "bucket": day2, "median_price_per_sqm": 14100.0, "sample_count": 2},
        {"district": "Olaya", "bucket": day1, "median_price_per_sqm": 9500.0, "sample_count": 4},
    ]
    pool = _pool(rows)
    with patch(POOL_PATH, return_value=pool):
        series = await AnalyticsRepository().get_grouped_price_history(None, 30, timedelta(days=1))
    sql = pool.fetch.call_args.args[0]
    assert "GROUP BY district, bucket" in sql and "time_bucket" in sql
    assert pool.fetch.await_count == 1
    assert [s["district"] for s in series] == ["KAFD", "Olaya"]
    assert [p["median_price_per_sqm"] for p in series[0]["points"]] == [14000.0, 14100.0]


async def test_get_listing_detail_missing_returns_none_without_flag_query() -> None:
    pool = _pool([])
    with patch(POOL_PATH, return_value=pool):
        assert await AnalyticsRepository().get_listing_detail("RYD-404") is None
    assert pool.fetch.await_count == 1


async def test_get_listing_detail_includes_flags_from_same_run() -> None:
    flagged = datetime(2026, 11, 2, tzinfo=timezone.utc)
    flags = [{"id": 11, "flag_type": "waqf", "severity": "critical", "description": None,
              "flagged_at": flagged}]
    pool = _pool([_scored_row()], flags)
    with patch(POOL_PATH, return_value=pool):
        detail = await AnalyticsRepository().get_listing_detail("RYD-1")
    assert detail is not None
    assert detail["normalized_at"] == datetime(2026, 11, 1, tzinfo=timezone.utc)
    assert detail["is_undervalued"] is True
    assert detail["compliance_flags"] == [
        {"id": 11, "flag_type": "waqf", "severity": "critical", "description": None,
         "flagged_at": flagged}
    ]
    assert pool.fetch.call_args.args[1:] == ("RYD-1", "run-9")


async def test_get_meta_empty_and_seeded() -> None:
    with patch(POOL_PATH, return_value=_pool([])):
        assert await AnalyticsRepository().get_meta() == {"districts": [], "property_types": []}
    rows = [
        {"kind": "district", "value": "Olaya", "listing_count": 2},
        {"kind": "property_type", "value": "villa", "listing_count": 2},
    ]
    with patch(POOL_PATH, return_value=_pool(rows)):
        meta = await AnalyticsRepository().get_meta()
    assert meta == {
        "districts": [{"district": "Olaya", "listing_count": 2}],
        "property_types": [{"property_type": "villa", "listing_count": 2}],
    }



@pytest.mark.parametrize("is_mock", [False, True, None])
async def test_data_mode_reaches_every_query_as_is_mock_param(is_mock: bool | None) -> None:
    repo = AnalyticsRepository()
    calls = [
        (repo.get_price_heatmap, (), -1),
        (repo.get_districts, (), -1),
        (repo.get_meta, (), -1),
        (repo.get_listing_detail, ("RYD-1",), -1),
        (repo.get_grouped_price_history, (None, 30, timedelta(days=1)), -1),
    ]
    for method, args, position in calls:
        pool = _pool([])
        with patch(POOL_PATH, return_value=pool):
            await method(*args, is_mock=is_mock)
        sql = pool.fetch.call_args.args[0]
        assert pool.fetch.call_args.args[position] is is_mock
        assert "::boolean IS NULL OR" in sql and "is_mock" in sql


async def test_listing_page_query_filters_before_ranking_and_keeps_limit_offset() -> None:
    from src.mcp_servers.postgres_server.analytics_repository import _LISTINGS_PAGE_SQL

    assert "LIMIT $6 OFFSET $7" in _LISTINGS_PAGE_SQL
    assert "(NOT $5::boolean OR NOT is_price_outlier)" in _LISTINGS_PAGE_SQL
    # The mode filter sits inside `latest`, so medians are per mode.
    latest = _LISTINGS_PAGE_SQL.split("district_medians AS")[0]
    assert "($4::boolean IS NULL OR cl.is_mock = $4::boolean)" in latest


async def test_kpi_last_run_respects_data_mode() -> None:
    from src.mcp_servers.postgres_server.analytics_repository import _KPI_SQL

    assert "($3::boolean IS NULL OR use_mock_data = $3::boolean)" in _KPI_SQL


async def test_seeded_price_history_is_written_as_demo() -> None:
    conn = AsyncMock()
    conn.transaction = MagicMock(return_value=_Ctx(None))
    pool = MagicMock()
    pool.acquire = MagicMock(return_value=_Ctx(conn))
    row = {"listing_id": "SEED-Olaya-00", "district": "Olaya", "price_sar": 1.0,
           "price_per_sqm": 1.0, "recorded_at": datetime(2026, 11, 1, tzinfo=timezone.utc)}
    with patch(POOL_PATH, return_value=pool):
        await AnalyticsRepository().replace_seeded_price_history([row], "SEED-")
    assert "is_mock) VALUES ($1, $2, $3, $4, $5, TRUE)" in conn.executemany.call_args.args[0]


class _Ctx:
    def __init__(self, value: Any) -> None:
        self._value = value

    async def __aenter__(self) -> Any:
        return self._value

    async def __aexit__(self, *_args: Any) -> bool:
        return False
