"""Unit tests for RunRepository / RunEventRepository (mocked asyncpg pool)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.core.exceptions import DataLayerError
from src.mcp_servers.postgres_server.run_repository import (
    RunEventRepository,
    RunRepository,
)

POOL_PATH = "src.mcp_servers.postgres_server.run_repository.get_pool"
NOW = datetime(2026, 11, 4, 9, 0, tzinfo=timezone.utc)


def _run_row(**overrides: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "run_id": "run-1", "status": "completed", "use_mock_data": True, "created_at": NOW, "started_at": NOW,
        "completed_at": NOW, "total_listings": 50, "params": '{"districts": ["Olaya"]}',
        "duration_seconds": Decimal("12.3456"), "report": "REPORT", "data_funnel": None,
    }
    row.update(overrides)
    return row


async def test_append_event_assigns_seq_in_sql_and_serialises_payload() -> None:
    pool = MagicMock()
    pool.fetchrow = AsyncMock(return_value={"seq": 3, "created_at": NOW})
    with patch(POOL_PATH, return_value=pool):
        seq = await RunEventRepository().append_event("run-1", "cleaning_agent", "completed", None, {"cleaned": 4})
    assert seq == 3
    sql, *params = pool.fetchrow.call_args.args
    assert "COALESCE(MAX(seq), 0) + 1" in sql
    assert params == ["run-1", "cleaning_agent", "completed", None, json.dumps({"cleaned": 4})]


async def test_list_events_empty_and_decodes_payload() -> None:
    pool = MagicMock()
    pool.fetch = AsyncMock(side_effect=[[], [
        {"seq": 4, "node": "run", "status": "started", "message": None, "payload": '{"mode": "demo"}', "created_at": NOW},
    ]])
    with patch(POOL_PATH, return_value=pool):
        repo = RunEventRepository()
        assert await repo.list_events("run-1") == []
        events = await repo.list_events("run-1", after_seq=3)
    assert events[0]["payload"] == {"mode": "demo"}
    assert pool.fetch.call_args.args[1:] == ("run-1", 3, 500)


async def test_get_run_missing_and_found() -> None:
    pool = MagicMock()
    pool.fetchrow = AsyncMock(side_effect=[None, _run_row()])
    with patch(POOL_PATH, return_value=pool):
        repo = RunRepository()
        assert await repo.get_run("nope") is None
        run = await repo.get_run("run-1")
    assert run is not None
    assert run["duration_seconds"] == 12.35
    assert run["params"] == {"districts": ["Olaya"]}
    assert run["report"] == "REPORT"
    assert run["use_mock_data"] is True


async def test_list_runs_handles_unfinished_runs() -> None:
    pool = MagicMock()
    pool.fetch = AsyncMock(return_value=[_run_row(status="queued", started_at=None, completed_at=None,
                                                  duration_seconds=None, params=None, total_listings=None)])
    with patch(POOL_PATH, return_value=pool):
        runs = await RunRepository().list_runs(20)
    assert runs[0]["duration_seconds"] is None
    assert runs[0]["params"] == {}
    assert runs[0]["total_listings"] == 0


async def test_mark_running_upserts_and_finish_keeps_full_report() -> None:
    pool = MagicMock()
    pool.execute = AsyncMock(return_value="UPDATE 1")
    with patch(POOL_PATH, return_value=pool):
        repo = RunRepository()
        await repo.mark_running("run-1", False)
        await repo.finish_run("run-1", "completed", "x" * 900, 12)
    upsert_sql, *upsert_params = pool.execute.call_args_list[0].args
    assert "ON CONFLICT (run_id) DO UPDATE" in upsert_sql
    assert "use_mock_data = EXCLUDED.use_mock_data" in upsert_sql
    assert upsert_params == ["run-1", False]
    finish_args = pool.execute.call_args_list[1].args
    assert len(finish_args[3]) == 500 and len(finish_args[4]) == 900  # summary truncated, report full


async def test_query_failure_raises_data_layer_error() -> None:
    pool = MagicMock()
    pool.fetch = AsyncMock(side_effect=RuntimeError("connection reset"))
    with patch(POOL_PATH, return_value=pool), pytest.raises(DataLayerError):
        await RunRepository().list_runs(5)



async def test_create_queued_run_stores_the_data_mode() -> None:
    pool = MagicMock()
    pool.execute = AsyncMock(return_value="INSERT 0 1")
    with patch(POOL_PATH, return_value=pool):
        await RunRepository().create_queued_run("run-9", {"districts": ["KAFD"]}, False)
    sql, *params = pool.execute.call_args.args
    assert "use_mock_data" in sql
    assert params == ["run-9", '{"districts": ["KAFD"]}', False]



async def test_finish_run_stores_funnel_and_get_run_decodes_it() -> None:
    funnel = {"found": 3, "valid": 1, "dropped": 2, "dropped_by_reason": {"missing_area": 2}}
    pool = MagicMock()
    pool.execute = AsyncMock(return_value="UPDATE 1")
    pool.fetchrow = AsyncMock(return_value=_run_row(status="completed_no_data", data_funnel=json.dumps(funnel)))
    with patch(POOL_PATH, return_value=pool):
        repo = RunRepository()
        await repo.finish_run("run-1", "completed_no_data", "NO DATA", 0, funnel)
        run = await repo.get_run("run-1")
    sql, *params = pool.execute.call_args.args
    assert "data_funnel = $6::jsonb" in sql
    assert params[5] == json.dumps(funnel)
    assert params[6] is None  # no step durations recorded
    assert run is not None and run["data_funnel"] == funnel and run["status"] == "completed_no_data"


async def test_finish_run_stores_step_durations_and_runs_return_them() -> None:
    durations = {"sourcing_agent": 4.2, "cleaning_agent": 9.87}
    pool = MagicMock()
    pool.execute = AsyncMock(return_value="UPDATE 1")
    pool.fetchrow = AsyncMock(return_value=_run_row(step_durations=json.dumps(durations)))
    with patch(POOL_PATH, return_value=pool):
        repo = RunRepository()
        await repo.finish_run("run-1", "completed", "REPORT", 3, None, step_durations=durations)
        run = await repo.get_run("run-1")
    sql, *params = pool.execute.call_args.args
    assert "step_durations = $7::jsonb" in sql
    assert params[6] == json.dumps(durations)
    assert run is not None and run["step_durations"] == durations


async def test_finish_run_without_funnel_stores_null() -> None:
    pool = MagicMock()
    pool.execute = AsyncMock(return_value="UPDATE 1")
    with patch(POOL_PATH, return_value=pool):
        await RunRepository().finish_run("run-1", "failed", "boom", 0)
    assert pool.execute.call_args.args[-2:] == (None, None)
