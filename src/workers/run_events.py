"""Run progress events emitted by the Celery pipeline task.

Events are written to ``run_events`` so the API can stream them (SSE) or
serve them for polling. Writing an event must never break the pipeline:
every failure is logged with its traceback and swallowed.
"""

from __future__ import annotations

import time
from collections.abc import Mapping
from typing import Any, Literal

from langchain_core.runnables import RunnableConfig

from src.core.logging_setup import get_logger
from src.mcp_servers.postgres_server.run_repository import RunEventRepository

logger = get_logger(__name__)

RUN_NODE = "run"
EventStatus = Literal["started", "completed", "failed"]
Counts = dict[str, int]

# State list fields that accumulate (operator.add) → payload key.
_APPEND_COUNTS: dict[str, str] = {
    "raw_listings": "raw",
    "cleaned_listings": "cleaned",
    "compliance_flags": "flags",
    "errors": "errors",
}


def empty_counts() -> Counts:
    """Zeroed key counts for a fresh run.

    Returns:
        Counts for raw, cleaned, undervalued, flags and errors.
    """
    return {"raw": 0, "cleaned": 0, "undervalued": 0, "flags": 0, "errors": 0}


def apply_writes(counts: Counts, writes: Mapping[str, Any]) -> Counts:
    """Fold one node's state writes into the running counts.

    Args:
        counts: Counts so far.
        writes: The node's returned state update.

    Returns:
        New counts (the input is not mutated).
    """
    updated = dict(counts)
    for field, key in _APPEND_COUNTS.items():
        value = writes.get(field)
        if isinstance(value, list):
            updated[key] += len(value)
    undervalued = writes.get("undervalued_listing_ids")
    if isinstance(undervalued, list):
        updated["undervalued"] = len(undervalued)
    return updated


def node_outcome(writes: Mapping[str, Any]) -> tuple[EventStatus, str | None]:
    """Agents catch their own errors and report them via ``current_phase``.

    Args:
        writes: The node's returned state update.

    Returns:
        ("failed", message) if the node reported a failed phase, else
        ("completed", None).
    """
    phase = writes.get("current_phase")
    if not isinstance(phase, str) or not (phase == "failed" or phase.endswith("_failed")):
        return "completed", None
    errors = writes.get("errors")
    last = errors[-1] if isinstance(errors, list) and errors else None
    message = str(last.get("error")) if isinstance(last, Mapping) and last.get("error") else phase
    return "failed", message


class RunEventEmitter:
    """Appends events for one run; never raises."""

    def __init__(self, run_id: str, repository: RunEventRepository | None = None) -> None:
        """Bind the emitter to a run.

        Args:
            run_id: Run the events belong to.
            repository: Event repository (defaults to the Postgres one).
        """
        self.run_id = run_id
        self._repository = repository or RunEventRepository()
        self.step_durations: dict[str, float] = {}
        self._started: dict[str, float] = {}

    def start_step(self, node: str) -> None:
        """Remember when a node started (monotonic clock).

        Args:
            node: Graph node name.
        """
        self._started[node] = time.monotonic()

    def finish_step(self, node: str) -> float | None:
        """Record a node's duration in ``step_durations``.

        Args:
            node: Graph node name.

        Returns:
            The duration in seconds, or None if the start was not seen.
        """
        started = self._started.pop(node, None)
        if started is None:
            return None
        duration = round(time.monotonic() - started, 3)
        self.step_durations[node] = round(self.step_durations.get(node, 0.0) + duration, 3)
        return duration

    async def emit(
        self,
        node: str,
        status: EventStatus,
        message: str | None = None,
        payload: Mapping[str, Any] | None = None,
    ) -> None:
        """Append one event, logging (not raising) on failure.

        Args:
            node: Graph node name, or ``RUN_NODE``.
            status: Event status.
            message: Optional detail.
            payload: Optional JSON-serialisable payload.
        """
        try:
            await self._repository.append_event(self.run_id, node, status, message, dict(payload or {}))
        except Exception:
            logger.error(
                "Run event write failed — pipeline continues",
                exc_info=True,
                extra={"run_id": self.run_id, "node": node, "event_status": status},
            )


async def stream_with_events(
    graph: Any,
    initial_state: Any,
    config: RunnableConfig,
    emitter: RunEventEmitter,
) -> Counts:
    """Run the graph, emitting a started/finished event per node.

    Uses LangGraph's ``tasks`` stream mode: a chunk with ``input`` marks a
    node start, a chunk with ``result`` its finish. A node's finish event
    carries its phase, its duration (``duration_seconds``, also collected in
    ``emitter.step_durations``), the data funnel (cleaning) and the sourcing
    report (sourcing, under ``sourcing``). If a node raises, a "failed" event is
    emitted for it and the exception is re-raised.

    Args:
        graph: Compiled LangGraph graph.
        initial_state: Initial ``AgentState``.
        config: Run config (thread_id).
        emitter: Event emitter for this run.

    Returns:
        Final key counts.
    """
    counts = empty_counts()
    running: str | None = None
    try:
        async for chunk in graph.astream(initial_state, config=config, stream_mode="tasks"):
            name = str(chunk.get("name", "unknown"))
            if "input" in chunk:
                running = name
                emitter.start_step(name)
                await emitter.emit(name, "started", payload=counts)
                continue
            writes = chunk.get("result")
            writes = writes if isinstance(writes, Mapping) else {}
            counts = apply_writes(counts, writes)
            status, message = node_outcome(writes)
            phase = writes.get("current_phase")
            funnel = writes.get("data_funnel")
            sourcing = writes.get("sourcing_report")
            duration = emitter.finish_step(name)
            extra = {
                **({"phase": phase} if isinstance(phase, str) else {}),
                **({"duration_seconds": duration} if duration is not None else {}),
                **({"funnel": funnel} if isinstance(funnel, Mapping) else {}),
                **({"sourcing": sourcing} if isinstance(sourcing, Mapping) and sourcing else {}),
            }
            await emitter.emit(name, status, message, {**counts, **extra})
            logger.info("Pipeline node finished", extra={"run_id": emitter.run_id, "node": name, "node_status": status})
            running = None
    except Exception as exc:
        if running is not None:
            emitter.finish_step(running)
            await emitter.emit(running, "failed", str(exc) or type(exc).__name__, counts)
        raise
    return counts
