"""Legacy live-row cleanup script: dry run by default, refuses production."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from scripts import mark_legacy_live_rows as script
from src.core.exceptions import ConfigurationError

CUTOFF = datetime(2026, 12, 24, 23, 35, tzinfo=timezone.utc)
ROW = {"id": 155, "run_id": "3048e368", "listing_id": "https://www.expatriates.com/x/", "district": "Al_Naseem",
       "detail": "33 SAR/m2", "created_at": CUTOFF}
PRICE_ROW = {**ROW, "id": 2315, "run_id": None}
RAW_ROW = {**ROW, "id": 58}
ROWS_BY_TABLE = {"FROM cleaned_listings": [ROW], "FROM price_history": [PRICE_ROW], "FROM raw_listings": [RAW_ROW]}


def rows_for(sql: str, *_: object) -> list[dict[str, Any]]:
    return next((rows for marker, rows in ROWS_BY_TABLE.items() if marker in sql), [])


def fake_pool(cutoff: datetime | None) -> MagicMock:
    pool = MagicMock()
    pool.fetchval = AsyncMock(return_value=cutoff)
    pool.fetch = AsyncMock(side_effect=rows_for)
    conn = MagicMock()
    conn.execute = AsyncMock(side_effect=lambda sql, ids: f"{sql.split()[0]} {len(ids)}")
    conn.tx = AsyncCM()
    conn.transaction = MagicMock(return_value=conn.tx)
    pool.acquire = MagicMock(return_value=AsyncCM(conn))
    pool.conn = conn
    return pool


class AsyncCM:
    """Async context manager that records how it was exited (a transaction rolls back on an exception)."""

    def __init__(self, value: Any = None) -> None:
        self.value = value
        self.exited_with: list[type[BaseException] | None] = []

    async def __aenter__(self) -> Any:
        return self.value

    async def __aexit__(self, exc_type: type[BaseException] | None, *_: object) -> None:
        self.exited_with.append(exc_type)


def test_refuses_production() -> None:
    with pytest.raises(ConfigurationError, match="production"):
        script.ensure_not_production("production")
    script.ensure_not_production("development")


def test_sql_marks_rows_and_never_deletes() -> None:
    assert set(script.LEGACY_SQL) == {"raw_listings", "cleaned_listings", "price_history"}
    for sql in [*script.LEGACY_SQL.values(), *script.APPLY_SQL.values()]:
        assert "DELETE" not in sql.upper() and "is_mock = FALSE" in sql
    assert all(sql.startswith("UPDATE") and "SET is_mock = TRUE" in sql for sql in script.APPLY_SQL.values())
    assert "r.portal IS NOT NULL" in script.CUTOFF_SQL


async def test_no_portal_based_run_means_nothing_is_legacy() -> None:
    pool = fake_pool(None)
    cutoff, rows = await script.find_legacy_rows(pool)
    assert cutoff is None and all(not table_rows for table_rows in rows.values())
    pool.fetch.assert_not_awaited()


async def run_script(apply: bool, app_env: str = "development", delete: bool = False) -> MagicMock:
    pool = fake_pool(CUTOFF)
    settings = MagicMock(app_env=app_env)
    with patch.object(script, "get_settings", return_value=settings), \
         patch.object(script, "initialize_pool", AsyncMock()), patch.object(script, "close_pool", AsyncMock()), \
         patch.object(script, "get_pool", return_value=pool):
        rows = await script.run(apply=apply, delete=delete)
    assert rows["cleaned_listings"] == [ROW]
    return pool


async def test_dry_run_lists_rows_without_changing_anything() -> None:
    pool = await run_script(apply=False)
    pool.acquire.assert_not_called()
    pool.conn.execute.assert_not_awaited()


async def test_apply_marks_rows_in_one_transaction() -> None:
    pool = await run_script(apply=True)
    calls = {call.args[0]: call.args[1] for call in pool.conn.execute.await_args_list}
    assert calls[script.APPLY_SQL["cleaned_listings"]] == [155]
    assert calls[script.APPLY_SQL["raw_listings"]] == [58]
    assert all(sql.startswith("UPDATE") for sql in calls)


async def test_production_is_refused_before_connecting() -> None:
    with patch.object(script, "get_settings", return_value=MagicMock(app_env="production")), \
         patch.object(script, "initialize_pool", AsyncMock()) as init:
        with pytest.raises(ConfigurationError):
            await script.run(apply=True)
    init.assert_not_awaited()


# ── --delete ──────────────────────────────────────────────────────────


def test_delete_sql_covers_only_cleaned_listings_and_price_history() -> None:
    assert script.DELETE_TABLES == ("cleaned_listings", "price_history")
    assert set(script.DELETE_SQL) == {"cleaned_listings", "price_history"}
    for table, sql in script.DELETE_SQL.items():
        assert sql.startswith(f"DELETE FROM {table} ") and "is_mock = FALSE" in sql and "id = ANY($1::int[])" in sql
    assert not any("raw_listings" in sql for sql in script.DELETE_SQL.values())


async def test_delete_dry_run_changes_nothing() -> None:
    pool = await run_script(apply=False, delete=True)
    pool.acquire.assert_not_called()
    pool.conn.execute.assert_not_awaited()


async def test_delete_apply_deletes_in_one_transaction_and_leaves_raw_listings() -> None:
    pool = await run_script(apply=True, delete=True)
    calls = [(call.args[0], call.args[1]) for call in pool.conn.execute.await_args_list]
    assert calls == [(script.DELETE_SQL["cleaned_listings"], [155]), (script.DELETE_SQL["price_history"], [2315])]
    assert pool.acquire.call_count == 1 and pool.conn.transaction.call_count == 1
    assert pool.conn.tx.exited_with == [None]  # committed


async def test_delete_rows_returns_counts() -> None:
    pool = fake_pool(CUTOFF)
    deleted = await script.delete_rows(pool, {"cleaned_listings": [ROW], "price_history": [PRICE_ROW, PRICE_ROW],
                                              "raw_listings": [RAW_ROW]})
    assert deleted == {"cleaned_listings": 1, "price_history": 2}


async def test_delete_error_rolls_back_and_raises() -> None:
    pool = fake_pool(CUTOFF)
    pool.conn.execute = AsyncMock(side_effect=["DELETE 1", RuntimeError("price_history locked")])
    with pytest.raises(RuntimeError, match="locked"):
        await script.delete_rows(pool, {"cleaned_listings": [ROW], "price_history": [PRICE_ROW]})
    assert pool.conn.tx.exited_with == [RuntimeError]  # transaction exited with the error → rolled back


async def test_delete_refused_in_production() -> None:
    with patch.object(script, "get_settings", return_value=MagicMock(app_env="production")), \
         patch.object(script, "initialize_pool", AsyncMock()) as init:
        with pytest.raises(ConfigurationError):
            await script.run(apply=True, delete=True)
    init.assert_not_awaited()


def test_affected_parses_status() -> None:
    assert script._affected("DELETE 9") == 9
    assert script._affected("DELETE 0") == 0
    assert script._affected("") == 0
