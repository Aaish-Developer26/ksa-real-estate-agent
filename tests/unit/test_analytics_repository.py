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


def _latest_row(listing_id: str, price_per_sqm: float, **overrides: Any) -> dict[str, Any]:
    """One row of ``_LATEST_SQL`` (latest snapshot, not yet scored)."""
    row: dict[str, Any] = {
        "listing_id": listing_id, "run_id": "run-9", "title_en": "Villa", "source_url": None,
        "price_sar": Decimal("2000000.00"), "area_sqm": Decimal("300.00"),
        "price_per_sqm": Decimal(str(price_per_sqm)), "district": "Olaya", "property_type": "villa",
        "is_waqf": False, "ad_licence_number": None, "is_price_outlier": False, "outlier_reason": None,
        "normalized_at": datetime(2026, 11, 1, tzinfo=timezone.utc),
    }
    row.update(overrides)
    return row


# Five Olaya listings → median 10,000 (L5 at 7,000 is 30% below).
OLAYA = [
    _latest_row("L1", 9_000), _latest_row("L2", 10_000), _latest_row("L3", 10_000),
    _latest_row("L4", 11_000), _latest_row("L5", 7_000),
]
KPI_ROW = {"high_risk_flag_count": 0, "last_run_at": None}


async def test_get_kpis_empty_db_returns_zeros_and_nulls() -> None:
    with patch(POOL_PATH, return_value=_pool([], [KPI_ROW])):
        kpis = await AnalyticsRepository().get_kpis()
    assert kpis["total_listings"] == 0
    assert kpis["median_price_per_sqm"] is None
    assert kpis["undervalued_count"] == 0


async def test_get_kpis_scores_in_python_and_passes_severities() -> None:
    row = {"high_risk_flag_count": 3, "last_run_at": datetime(2026, 11, 1, tzinfo=timezone.utc)}
    pool = _pool(OLAYA, [row])
    with patch(POOL_PATH, return_value=pool):
        kpis = await AnalyticsRepository().get_kpis()
    assert kpis["total_listings"] == 5
    assert kpis["median_price_per_sqm"] == 10_000
    assert kpis["undervalued_count"] == 1
    assert kpis["high_risk_flag_count"] == 3
    assert pool.fetch.call_args.args[1:] == (["high", "critical"], False)


async def test_get_price_history_passes_bucket_days_district() -> None:
    pool = _pool([{"bucket": datetime(2026, 10, 1, tzinfo=timezone.utc),
                   "median_price_per_sqm": 9000.0, "sample_count": 3}])
    with patch(POOL_PATH, return_value=pool):
        points = await AnalyticsRepository().get_price_history("Olaya", 90, timedelta(days=1))
    assert "time_bucket" in pool.fetch.call_args.args[0]
    assert pool.fetch.call_args.args[1:] == (timedelta(days=1), 90, "Olaya", False)
    assert points[0]["sample_count"] == 3


async def test_get_scored_listings_empty_skips_flag_query() -> None:
    pool = _pool([])
    with patch(POOL_PATH, return_value=pool):
        page = await AnalyticsRepository().get_scored_listings(None, None, None, 50, 0)
    assert page == {"total": 0, "items": []}
    assert pool.fetch.await_count == 1


async def test_get_scored_listings_uses_shared_median_benchmark_and_flags() -> None:
    flags = [{"listing_id": "L5", "run_id": "run-9", "flag_type": "waqf_property",
              "severity": "critical", "description": None}]
    pool = _pool(OLAYA, flags)
    with patch(POOL_PATH, return_value=pool):
        page = await AnalyticsRepository().get_scored_listings("Olaya", None, 10.0, 50, 0)
    assert page["total"] == 2  # L5 (30%) and L1 (10%)
    first = page["items"][0]
    assert first["listing_id"] == "L5"
    assert first["district_median_price_per_sqm"] == 10_000
    assert first["benchmark_listing_count"] == 5
    assert first["discount_vs_district_median_pct"] == 30.0
    assert first["is_undervalued"] is True
    assert first["compliance_flags"][0]["severity"] == "critical"
    assert page["items"][1]["compliance_flags"] == []
    assert pool.fetch.call_args.args[1:] == (["L5", "L1"], ["run-9", "run-9"])


async def test_outliers_are_left_out_of_the_benchmark_and_never_undervalued() -> None:
    rows = [*OLAYA, _latest_row("OUT", 1_000, is_price_outlier=True, outlier_reason="x")]
    with patch(POOL_PATH, return_value=_pool(rows, [])):
        page = await AnalyticsRepository().get_scored_listings(None, None, None, 50, 0)
    by_id = {item["listing_id"]: item for item in page["items"]}
    assert by_id["OUT"]["district_median_price_per_sqm"] == 10_000  # median of the 5 others
    assert by_id["OUT"]["benchmark_listing_count"] == 5
    assert by_id["OUT"]["is_undervalued"] is False


async def test_thin_district_has_no_benchmark_and_sorts_last() -> None:
    rows = [*OLAYA, _latest_row("THIN", 1_000, district="Al_Malqa")]
    with patch(POOL_PATH, return_value=_pool(rows, [])):
        page = await AnalyticsRepository().get_scored_listings(None, None, None, 50, 0)
    last = page["items"][-1]
    assert last["listing_id"] == "THIN"
    assert last["district_median_price_per_sqm"] is None
    assert last["discount_vs_district_median_pct"] is None
    assert last["is_undervalued"] is False
    with patch(POOL_PATH, return_value=_pool(rows, [])):
        filtered = await AnalyticsRepository().get_scored_listings(None, None, 0.0, 50, 0)
    assert "THIN" not in [item["listing_id"] for item in filtered["items"]]


async def test_listing_page_offset_and_limit_apply_after_sorting() -> None:
    with patch(POOL_PATH, return_value=_pool(OLAYA, [])):
        page = await AnalyticsRepository().get_scored_listings(None, None, None, 2, 1)
    assert page["total"] == 5
    assert [item["listing_id"] for item in page["items"]] == ["L1", "L2"]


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
    pool = _pool([_latest_row("RYD-1", 6_666.67), *OLAYA], flags)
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


async def test_latest_query_keeps_the_mode_filter() -> None:
    from src.mcp_servers.postgres_server.analytics_repository import (
        _KPI_SQL,
        _LATEST_SQL,
    )

    assert "($1::boolean IS NULL OR cl.is_mock = $1::boolean)" in _LATEST_SQL
    assert "DISTINCT ON (cl.listing_id)" in _LATEST_SQL
    assert "($2::boolean IS NULL OR use_mock_data = $2::boolean)" in _KPI_SQL


async def test_latest_price_points_for_the_analyst() -> None:
    pool = _pool([{"listing_id": "L1", "district": "Olaya", "price_per_sqm": Decimal("9000.5"),
                   "is_price_outlier": None}])
    with patch(POOL_PATH, return_value=pool):
        points = await AnalyticsRepository().get_latest_price_points(["Olaya"], False)
    assert points[0].price_per_sqm == 9000.5 and points[0].is_price_outlier is False
    assert pool.fetch.call_args.args[1:] == (False, ["Olaya"])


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
