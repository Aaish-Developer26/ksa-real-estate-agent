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


def fake_pool(cutoff: datetime | None) -> MagicMock:
    pool = MagicMock()
    pool.fetchval = AsyncMock(return_value=cutoff)
    pool.fetch = AsyncMock(side_effect=lambda sql, *_: [ROW] if "FROM cleaned_listings" in sql else [])
    conn = MagicMock()
    conn.execute = AsyncMock(return_value="UPDATE 1")
    conn.transaction = MagicMock(return_value=AsyncCM())
    pool.acquire = MagicMock(return_value=AsyncCM(conn))
    pool.conn = conn
    return pool


class AsyncCM:
    def __init__(self, value: Any = None) -> None:
        self.value = value

    async def __aenter__(self) -> Any:
        return self.value

    async def __aexit__(self, *_: object) -> None:
        return None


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


async def run_script(apply: bool, app_env: str = "development") -> MagicMock:
    pool = fake_pool(CUTOFF)
    settings = MagicMock(app_env=app_env)
    with patch.object(script, "get_settings", return_value=settings), \
         patch.object(script, "initialize_pool", AsyncMock()), patch.object(script, "close_pool", AsyncMock()), \
         patch.object(script, "get_pool", return_value=pool):
        rows = await script.run(apply=apply)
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
    assert calls[script.APPLY_SQL["raw_listings"]] == []


async def test_production_is_refused_before_connecting() -> None:
    with patch.object(script, "get_settings", return_value=MagicMock(app_env="production")), \
         patch.object(script, "initialize_pool", AsyncMock()) as init:
        with pytest.raises(ConfigurationError):
            await script.run(apply=True)
    init.assert_not_awaited()
