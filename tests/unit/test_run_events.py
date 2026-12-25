"""Unit tests for run event emission (fake graph, fake repository)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import pytest

from src.workers.run_events import (
    RunEventEmitter,
    apply_writes,
    empty_counts,
    node_outcome,
    stream_with_events,
)


class RecordingRepo:
    """Captures appended events; optionally fails every write."""

    def __init__(self, fail: bool = False) -> None:
        self.events: list[tuple[str, str, str | None, dict[str, Any]]] = []
        self.fail = fail

    async def append_event(
        self, run_id: str, node: str, status: str, message: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> int:
        if self.fail:
            raise RuntimeError("db down")
        self.events.append((node, status, message, payload or {}))
        return len(self.events)


class FakeGraph:
    """Yields LangGraph `tasks`-mode chunks; optionally raises inside a node."""

    def __init__(self, nodes: list[tuple[str, dict[str, Any]]], raise_in: str | None = None) -> None:
        self.nodes = nodes
        self.raise_in = raise_in

    async def astream(self, state: Any, config: Any = None, stream_mode: str = "updates") -> AsyncIterator[dict[str, Any]]:
        assert stream_mode == "tasks"
        for name, writes in self.nodes:
            yield {"id": name, "name": name, "input": state, "triggers": ()}
            if name == self.raise_in:
                raise RuntimeError(f"boom in {name}")
            yield {"id": name, "name": name, "error": None, "result": writes, "interrupts": []}


HAPPY_PATH = [
    ("sourcing_agent", {"raw_listings": [1, 2, 3], "current_phase": "sourcing_complete"}),
    ("cleaning_agent", {"cleaned_listings": [1, 2], "current_phase": "cleaning_complete"}),
    ("analyst_agent", {"undervalued_listing_ids": ["a"], "current_phase": "analysis_complete"}),
    ("risk_agent", {"compliance_flags": [1, 2, 3, 4], "current_phase": "risk_complete"}),
    ("report_node", {"investment_report": "R", "current_phase": "complete"}),
]


def test_apply_writes_accumulates_lists_and_replaces_undervalued() -> None:
    counts = apply_writes(empty_counts(), {"raw_listings": [1, 2], "errors": [{"e": "x"}]})
    counts = apply_writes(counts, {"raw_listings": [3], "undervalued_listing_ids": ["a", "b"]})
    assert counts == {"raw": 3, "cleaned": 0, "undervalued": 2, "flags": 0, "errors": 1}


def test_node_outcome_reads_agent_reported_failures() -> None:
    assert node_outcome({"current_phase": "cleaning_complete"}) == ("completed", None)
    assert node_outcome({"current_phase": "sourcing_failed", "errors": [{"error": "rate limited"}]}) == (
        "failed", "rate limited",
    )
    assert node_outcome({"current_phase": "failed"}) == ("failed", "failed")


async def test_events_are_emitted_in_node_order_with_running_counts() -> None:
    repo = RecordingRepo()
    counts = await stream_with_events(FakeGraph(HAPPY_PATH), object(), {}, RunEventEmitter("run-1", repo))  # type: ignore[arg-type]

    assert [(node, status) for node, status, _, _ in repo.events] == [
        (name, status) for name, _ in HAPPY_PATH for status in ("started", "completed")
    ]
    cleaning_done = repo.events[3]
    assert cleaning_done[3]["raw"] == 3 and cleaning_done[3]["cleaned"] == 2
    assert cleaning_done[3]["phase"] == "cleaning_complete"
    assert counts == {"raw": 3, "cleaned": 2, "undervalued": 1, "flags": 4, "errors": 0}


async def test_agent_reported_failure_marks_node_failed_and_continues() -> None:
    repo = RecordingRepo()
    nodes = [
        ("sourcing_agent", {"current_phase": "sourcing_failed", "errors": [{"error": "no results"}]}),
        ("error_node", {"investment_report": "Pipeline failed", "current_phase": "failed"}),
    ]
    await stream_with_events(FakeGraph(nodes), object(), {}, RunEventEmitter("run-1", repo))  # type: ignore[arg-type]
    assert repo.events[1][:3] == ("sourcing_agent", "failed", "no results")
    assert repo.events[2][:2] == ("error_node", "started")


async def test_node_exception_emits_failed_event_then_reraises() -> None:
    repo = RecordingRepo()
    graph = FakeGraph(HAPPY_PATH, raise_in="analyst_agent")
    with pytest.raises(RuntimeError, match="boom in analyst_agent"):
        await stream_with_events(graph, object(), {}, RunEventEmitter("run-1", repo))  # type: ignore[arg-type]
    assert repo.events[-1][:3] == ("analyst_agent", "failed", "boom in analyst_agent")


async def test_event_write_failures_never_break_the_pipeline() -> None:
    counts = await stream_with_events(FakeGraph(HAPPY_PATH), object(), {}, RunEventEmitter("run-1", RecordingRepo(fail=True)))  # type: ignore[arg-type]
    assert counts["flags"] == 4


async def test_sourcing_report_rides_on_the_sourcing_event_completed_or_failed() -> None:
    report = {"outcome": "failed", "reason": "All 1 searches failed", "queries": [{"query": "q", "results": 0, "error": "401"}]}
    nodes = [
        ("sourcing_agent", {"current_phase": "sourcing_failed", "errors": [{"error": "All 1 searches failed"}], "sourcing_report": report}),
        ("error_node", {"current_phase": "failed"}),
    ]
    repo = RecordingRepo()
    await stream_with_events(FakeGraph(nodes), object(), {}, RunEventEmitter("run-1", repo))  # type: ignore[arg-type]
    node, status, message, payload = repo.events[1]
    assert (node, status, message) == ("sourcing_agent", "failed", "All 1 searches failed")
    assert payload["sourcing"] == report
    assert "sourcing" not in repo.events[3][3]  # error_node has no report


async def test_nodes_without_a_sourcing_report_carry_none() -> None:
    repo = RecordingRepo()
    await stream_with_events(FakeGraph(HAPPY_PATH), object(), {}, RunEventEmitter("run-1", repo))  # type: ignore[arg-type]
    assert all("sourcing" not in payload for *_, payload in repo.events)


async def test_finish_events_carry_step_durations() -> None:
    repo = RecordingRepo()
    emitter = RunEventEmitter("run-1", repo)
    await stream_with_events(FakeGraph(HAPPY_PATH), object(), {}, emitter)  # type: ignore[arg-type]
    finished = [event for event in repo.events if event[1] == "completed"]
    assert finished and all("duration_seconds" in event[3] for event in finished)
    assert set(emitter.step_durations) == {event[0] for event in finished}
    assert all(seconds >= 0 for seconds in emitter.step_durations.values())
