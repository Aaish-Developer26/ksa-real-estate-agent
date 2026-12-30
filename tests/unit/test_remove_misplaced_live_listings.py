"""One-off removal of the two misplaced live listings: dry run by default, refuses production."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from scripts import remove_misplaced_live_listings as script
from src.core.exceptions import ConfigurationError

WHEN = datetime(2026, 12, 24, 23, 36, tzinfo=timezone.utc)
CLEANED = [
    {"id": 163, "run_id": "69075eb9", "listing_id": "BAYUT-88102409", "district": "Olaya",
     "detail": "10397 SAR/m2", "created_at": WHEN},
    {"id": 187, "run_id": "defa39c7", "listing_id": "BAYUT-88053218", "district": "Al_Nakheel",
     "detail": "1290 SAR/m2", "created_at": WHEN},
]
PRICES = [{**CLEANED[0], "id": 2323, "run_id": None}]


class AsyncCM:
    """Async context manager recording how it was exited (a transaction rolls back on an exception)."""

    def __init__(self, value: Any = None) -> None:
        self.value = value
        self.exited_with: list[type[BaseException] | None] = []

    async def __aenter__(self) -> Any:
        return self.value

    async def __aexit__(self, exc_type: type[BaseException] | None, *_: object) -> None:
        self.exited_with.append(exc_type)


def fake_pool(fail: bool = False) -> MagicMock:
    pool = MagicMock()
    pool.fetch = AsyncMock(side_effect=lambda sql, _ids: CLEANED if "FROM cleaned_listings" in sql else PRICES)
    conn = MagicMock()

    async def execute(sql: str, ids: list[int], listing_ids: list[str]) -> str:
        if fail and "price_history" in sql:
            raise RuntimeError("disk full")
        return f"DELETE {len(ids)}"

    conn.execute = AsyncMock(side_effect=execute)
    conn.tx = AsyncCM()
    conn.transaction = MagicMock(return_value=conn.tx)
    pool.acquire = MagicMock(return_value=AsyncCM(conn))
    pool.conn = conn
    return pool


async def run_script(apply: bool, app_env: str = "development", fail: bool = False) -> MagicMock:
    pool = fake_pool(fail)
    with patch.object(script, "get_settings", return_value=MagicMock(app_env=app_env)), \
            patch.object(script, "initialize_pool", AsyncMock()), patch.object(script, "close_pool", AsyncMock()), \
            patch.object(script, "get_pool", return_value=pool):
        await script.run(apply=apply)
    return pool


def test_targets_exactly_the_two_listings_live_rows_only() -> None:
    assert set(script.MISPLACED) == {"BAYUT-88102409", "BAYUT-88053218"}
    assert script.TABLES == ("cleaned_listings", "price_history")
    for sql in [*script.SELECT_SQL.values(), *script.DELETE_SQL.values()]:
        assert "is_mock = FALSE" in sql and "raw_listings" not in sql
    assert all("listing_id = ANY($2::text[])" in sql for sql in script.DELETE_SQL.values())


async def test_dry_run_lists_rows_and_changes_nothing() -> None:
    pool = await run_script(apply=False)
    assert pool.fetch.await_args_list[0].args[1] == ["BAYUT-88102409", "BAYUT-88053218"]
    pool.acquire.assert_not_called()


async def test_apply_deletes_cleaned_and_price_rows_in_one_transaction() -> None:
    pool = await run_script(apply=True)
    calls = pool.conn.execute.await_args_list
    assert [call.args[0].split()[2] for call in calls] == ["cleaned_listings", "price_history"]
    assert calls[0].args[1:] == ([163, 187], ["BAYUT-88102409", "BAYUT-88053218"])
    assert calls[1].args[1] == [2323]
    assert pool.conn.transaction.call_count == 1 and pool.conn.tx.exited_with == [None]


async def test_failure_rolls_back_and_re_raises() -> None:
    with pytest.raises(RuntimeError, match="disk full"):
        await run_script(apply=True, fail=True)


async def test_refuses_production_before_connecting() -> None:
    with patch.object(script, "initialize_pool", AsyncMock()) as init, pytest.raises(ConfigurationError):
        with patch.object(script, "get_settings", return_value=MagicMock(app_env="production")):
            await script.run(apply=True)
    init.assert_not_awaited()
