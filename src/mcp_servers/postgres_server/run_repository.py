"""Repositories for pipeline runs (``analysis_runs``) and their event timeline (``run_events``)."""

from __future__ import annotations

import json
from typing import Any

from src.core.database import get_pool
from src.core.exceptions import DataLayerError
from src.core.logging_setup import get_logger

logger = get_logger(__name__)

TERMINAL_RUN_STATUSES: frozenset[str] = frozenset({"completed", "completed_no_data", "failed"})

_RUN_COLUMNS: str = """
    run_id, status, use_mock_data, created_at, started_at, completed_at, total_listings, params,
    step_durations,
    EXTRACT(EPOCH FROM (completed_at - COALESCE(started_at, created_at))) AS duration_seconds
"""

_CREATE_QUEUED_SQL: str = (
    "INSERT INTO analysis_runs (run_id, status, params, use_mock_data) "
    "VALUES ($1, 'queued', $2::jsonb, $3)"
)

# Upsert: the API pre-creates 'queued' rows; legacy /analyze runs have none yet.
_MARK_RUNNING_SQL: str = """
INSERT INTO analysis_runs (run_id, status, started_at, use_mock_data) VALUES ($1, 'running', NOW(), $2)
ON CONFLICT (run_id) DO UPDATE
SET status = 'running', started_at = NOW(), completed_at = NULL, use_mock_data = EXCLUDED.use_mock_data
"""

_FINISH_SQL: str = """
UPDATE analysis_runs
SET status = $2, summary = $3, report = $4, total_listings = $5, data_funnel = $6::jsonb,
    step_durations = $7::jsonb, completed_at = NOW()
WHERE run_id = $1
"""

_LIST_RUNS_SQL: str = f"SELECT {_RUN_COLUMNS} FROM analysis_runs ORDER BY created_at DESC LIMIT $1"

_GET_RUN_SQL: str = (
    f"SELECT {_RUN_COLUMNS}, COALESCE(report, summary) AS report, data_funnel "
    "FROM analysis_runs WHERE run_id = $1"
)

# seq is assigned per run in the same statement; UNIQUE (run_id, seq) guards races.
_APPEND_EVENT_SQL: str = """
INSERT INTO run_events (run_id, seq, node, status, message, payload)
SELECT $1, COALESCE(MAX(seq), 0) + 1, $2, $3, $4, $5::jsonb
FROM run_events WHERE run_id = $1
RETURNING seq, created_at
"""

_LIST_EVENTS_SQL: str = """
SELECT seq, node, status, message, payload, created_at
FROM run_events WHERE run_id = $1 AND seq > $2
ORDER BY seq
LIMIT $3
"""


def _decode_json(value: Any) -> dict[str, Any]:
    """Decode a JSONB column (asyncpg returns text by default).

    Args:
        value: JSON text, an already-decoded dict, or None.

    Returns:
        The decoded object, or an empty dict for NULL.
    """
    if value is None:
        return {}
    if isinstance(value, str):
        decoded: dict[str, Any] = json.loads(value)
        return decoded
    return dict(value)


def _run_row_to_dict(row: Any) -> dict[str, Any]:
    """Map an ``analysis_runs`` row to a plain dict.

    Args:
        row: asyncpg Record selected with ``_RUN_COLUMNS``.

    Returns:
        Dict ready for the run response models.
    """
    duration = row["duration_seconds"]
    return {
        "run_id": row["run_id"],
        "status": row["status"],
        "use_mock_data": bool(row["use_mock_data"]),
        "created_at": row["created_at"],
        "started_at": row["started_at"],
        "completed_at": row["completed_at"],
        "duration_seconds": None if duration is None else round(float(duration), 2),
        "total_listings": int(row["total_listings"] or 0),
        "params": _decode_json(row["params"]),
        "step_durations": _decode_json(row.get("step_durations")) or None,
    }


class _Repository:
    """Shared query helper that wraps failures in ``DataLayerError``."""

    async def _run(self, operation: str, method: str, sql: str, *params: Any) -> Any:
        """Execute ``pool.<method>(sql, *params)``.

        Args:
            operation: Operation name for logs and error context.
            method: asyncpg pool method: "fetch", "fetchrow" or "execute".
            sql: SQL statement.
            *params: Positional query parameters.

        Returns:
            The asyncpg result.

        Raises:
            DataLayerError: If the pool is unavailable or the query fails.
        """
        try:
            pool = get_pool()
            return await getattr(pool, method)(sql, *params)
        except DataLayerError:
            raise
        except Exception as exc:
            logger.error("Run query failed", exc_info=True, extra={"operation": operation})
            raise DataLayerError(
                "Run query failed", context={"operation": operation, "error": str(exc)}
            ) from exc


class RunRepository(_Repository):
    """Lifecycle and read access for ``analysis_runs``."""

    async def create_queued_run(self, run_id: str, params: dict[str, Any], use_mock_data: bool) -> None:
        """Insert a run in 'queued' state before the task is enqueued.

        Args:
            run_id: New run identifier.
            params: Request parameters recorded with the run.
            use_mock_data: The run's data mode (True = demo).

        Raises:
            DataLayerError: If the insert fails.
        """
        await self._run(
            "create_queued_run", "execute", _CREATE_QUEUED_SQL, run_id, json.dumps(params), use_mock_data
        )
        logger.info("Run queued", extra={"run_id": run_id})

    async def mark_running(self, run_id: str, use_mock_data: bool) -> None:
        """Mark a run as started by the worker (creating it if absent).

        Args:
            run_id: Run identifier.
            use_mock_data: The run's data mode (legacy /analyze runs have no row yet).

        Raises:
            DataLayerError: If the upsert fails.
        """
        await self._run("mark_running", "execute", _MARK_RUNNING_SQL, run_id, use_mock_data)

    async def finish_run(
        self,
        run_id: str,
        status: str,
        report: str,
        total_listings: int,
        data_funnel: dict[str, Any] | None = None,
        step_durations: dict[str, float] | None = None,
    ) -> None:
        """Record the terminal status and full report of a run.

        Args:
            run_id: Run identifier.
            status: "completed", "completed_no_data" or "failed".
            report: Full investment report (or failure description).
            total_listings: Cleaned listings processed.
            data_funnel: found → valid → dropped-by-reason counts, if recorded.
            step_durations: Seconds spent per graph node, if recorded.

        Raises:
            DataLayerError: If the update fails.
        """
        await self._run(
            "finish_run", "execute", _FINISH_SQL,
            run_id, status, report[:500], report, total_listings,
            json.dumps(data_funnel) if data_funnel else None,
            json.dumps(step_durations) if step_durations else None,
        )
        logger.info("Run finished", extra={"run_id": run_id, "status": status})

    async def list_runs(self, limit: int) -> list[dict[str, Any]]:
        """Most recent runs first.

        Args:
            limit: Maximum runs to return.

        Returns:
            Run dicts with status and duration.

        Raises:
            DataLayerError: If the query fails.
        """
        rows = await self._run("list_runs", "fetch", _LIST_RUNS_SQL, limit)
        return [_run_row_to_dict(row) for row in rows]

    async def get_run(self, run_id: str) -> dict[str, Any] | None:
        """One run including its report text.

        Args:
            run_id: Run identifier.

        Returns:
            Run dict with ``report``, or None if the run does not exist.

        Raises:
            DataLayerError: If the query fails.
        """
        row = await self._run("get_run", "fetchrow", _GET_RUN_SQL, run_id)
        if row is None:
            return None
        funnel = _decode_json(row["data_funnel"])
        return {**_run_row_to_dict(row), "report": row["report"], "data_funnel": funnel or None}


class RunEventRepository(_Repository):
    """Append-only progress events per run, ordered by ``seq``."""

    async def append_event(
        self,
        run_id: str,
        node: str,
        status: str,
        message: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> int:
        """Append one event; ``seq`` is the next number for this run.

        Args:
            run_id: Run the event belongs to.
            node: Graph node name, or "run" for whole-run events.
            status: "started", "completed" or "failed".
            message: Optional human-readable detail.
            payload: Optional JSON payload (key counts).

        Returns:
            The assigned ``seq``.

        Raises:
            DataLayerError: If the insert fails.
        """
        row = await self._run(
            "append_event", "fetchrow", _APPEND_EVENT_SQL,
            run_id, node, status, message, json.dumps(payload or {}),
        )
        return int(row["seq"])

    async def list_events(self, run_id: str, after_seq: int = 0, limit: int = 500) -> list[dict[str, Any]]:
        """Events with ``seq > after_seq``, oldest first.

        Args:
            run_id: Run identifier.
            after_seq: Only return events after this sequence number.
            limit: Maximum events per call.

        Returns:
            Event dicts.

        Raises:
            DataLayerError: If the query fails.
        """
        rows = await self._run("list_events", "fetch", _LIST_EVENTS_SQL, run_id, after_seq, limit)
        return [
            {
                "seq": int(row["seq"]),
                "node": row["node"],
                "status": row["status"],
                "message": row["message"],
                "payload": _decode_json(row["payload"]),
                "created_at": row["created_at"],
            }
            for row in rows
        ]
