"""Server-Sent Events stream of a run's progress events.

The worker writes events to Postgres; this generator polls for new ones
and pushes them to the client, so no broker fan-out is needed.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass

from src.api.schemas.runs import RunEvent
from src.core.exceptions import DataLayerError
from src.core.logging_setup import get_logger
from src.mcp_servers.postgres_server.run_repository import (
    TERMINAL_RUN_STATUSES,
    RunEventRepository,
    RunRepository,
)

logger = get_logger(__name__)


@dataclass(frozen=True)
class StreamTiming:
    """Polling cadence of the stream (overridable in tests)."""

    poll_seconds: float = 1.0
    heartbeat_seconds: float = 15.0
    max_seconds: float = 30 * 60
    retry_ms: int = 3000


def sse_message(data: str, event: str | None = None, event_id: int | None = None) -> str:
    """Format one SSE message.

    Args:
        data: Payload (single line JSON).
        event: Optional event name.
        event_id: Optional id; the browser resends it as Last-Event-ID.

    Returns:
        The wire-format message, terminated by a blank line.
    """
    lines = [f"id: {event_id}"] if event_id is not None else []
    if event is not None:
        lines.append(f"event: {event}")
    lines.append(f"data: {data}")
    return "\n".join(lines) + "\n\n"


async def run_event_stream(
    run_id: str,
    after_seq: int,
    runs: RunRepository,
    events: RunEventRepository,
    is_disconnected: Callable[[], Awaitable[bool]],
    timing: StreamTiming = StreamTiming(),
) -> AsyncIterator[str]:
    """Yield SSE messages for events after ``after_seq`` until the run finishes.

    Status is read *before* events each cycle: the worker writes its final
    event before the terminal status, so seeing a terminal status guarantees
    the following event read includes the final event.

    Args:
        run_id: Run to stream.
        after_seq: Resume point (from ``after_seq`` or Last-Event-ID).
        runs: Run repository.
        events: Event repository.
        is_disconnected: Returns True once the client has gone away.
        timing: Poll / heartbeat cadence.

    Yields:
        SSE-formatted messages: ``run_event`` per event, ``: heartbeat``
        comments, and a final ``end`` event.
    """
    cursor = after_seq
    started = last_sent = time.monotonic()
    yield f"retry: {timing.retry_ms}\n\n"
    logger.info("Run stream opened", extra={"run_id": run_id, "after_seq": after_seq})
    try:
        while not await is_disconnected():
            run = await runs.get_run(run_id)
            finished = run is None or run["status"] in TERMINAL_RUN_STATUSES
            for event in await events.list_events(run_id, cursor):
                cursor = event["seq"]
                last_sent = time.monotonic()
                yield sse_message(RunEvent.model_validate(event).model_dump_json(), "run_event", cursor)
            if finished:
                status = run["status"] if run else "missing"
                yield sse_message(json.dumps({"run_id": run_id, "status": status}), "end")
                logger.info("Run stream ended", extra={"run_id": run_id, "run_status": status})
                return
            now = time.monotonic()
            if now - last_sent >= timing.heartbeat_seconds:
                last_sent = now
                yield ": heartbeat\n\n"
            if now - started >= timing.max_seconds:
                logger.info("Run stream reached max duration", extra={"run_id": run_id})
                return
            await asyncio.sleep(timing.poll_seconds)
        logger.info("Run stream client disconnected", extra={"run_id": run_id, "last_seq": cursor})
    except asyncio.CancelledError:
        logger.info("Run stream cancelled", extra={"run_id": run_id, "last_seq": cursor})
        raise
    except DataLayerError:
        logger.error("Run stream data layer failure", exc_info=True, extra={"run_id": run_id})
        yield sse_message(json.dumps({"detail": "Data store is unavailable"}), "error")
