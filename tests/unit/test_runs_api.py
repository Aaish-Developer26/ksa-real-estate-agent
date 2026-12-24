"""Unit tests for /api/v1/runs, including the SSE stream (fake repositories)."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import datetime, timezone
from typing import Any
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from src.api.dependencies import get_run_event_repository, get_run_repository
from src.api.main import app
from src.api.routes.runs import get_stream_timing
from src.api.run_stream import StreamTiming

client = TestClient(app, raise_server_exceptions=False)
BASE = "/api/v1/runs"
NOW = datetime(2026, 11, 4, 9, 0, tzinfo=timezone.utc)
TASK = "src.workers.tasks.run_analysis_pipeline.apply_async"


def _run(run_id: str = "run-1", status: str = "running") -> dict[str, Any]:
    return {
        "run_id": run_id, "status": status, "use_mock_data": True, "created_at": NOW, "started_at": NOW,
        "completed_at": NOW if status in {"completed", "failed"} else None,
        "duration_seconds": 4.2 if status in {"completed", "failed"} else None,
        "total_listings": 5, "params": {"districts": ["Olaya"]}, "report": "REPORT" if status == "completed" else None,
        "data_funnel": {"found": 4, "valid": 0, "dropped": 4,
                        "dropped_by_reason": {"missing_price": 1, "missing_area": 3}} if status == "completed_no_data" else None,
    }


def _event(seq: int, node: str, status: str) -> dict[str, Any]:
    return {"seq": seq, "node": node, "status": status, "message": None, "payload": {"raw": seq}, "created_at": NOW}


class FakeRuns:
    """Run store; `statuses` is consumed one per get_run call (last value sticks)."""

    def __init__(self, runs: dict[str, list[str]] | None = None) -> None:
        self.statuses = runs or {}
        self.queued: list[tuple[str, dict[str, Any], bool]] = []
        self.finished: list[tuple[str, str]] = []
        self.on_get: Any = None

    async def get_run(self, run_id: str) -> dict[str, Any] | None:
        if run_id not in self.statuses:
            return None
        sequence = self.statuses[run_id]
        status = sequence.pop(0) if len(sequence) > 1 else sequence[0]
        if self.on_get:
            self.on_get()
        return _run(run_id, status)

    async def list_runs(self, limit: int) -> list[dict[str, Any]]:
        return [_run(r, s[-1]) for r, s in self.statuses.items()][:limit]

    async def create_queued_run(self, run_id: str, params: dict[str, Any], use_mock_data: bool) -> None:
        self.queued.append((run_id, params, use_mock_data))

    async def finish_run(self, run_id: str, status: str, report: str, total_listings: int) -> None:
        self.finished.append((run_id, status))


class FakeEvents:
    def __init__(self, events: list[dict[str, Any]] | None = None) -> None:
        self.events = events or []
        self.after_seqs: list[int] = []

    async def list_events(self, run_id: str, after_seq: int = 0, limit: int = 500) -> list[dict[str, Any]]:
        self.after_seqs.append(after_seq)
        return [e for e in self.events if e["seq"] > after_seq][:limit]


@pytest.fixture
def fakes() -> Iterator[tuple[FakeRuns, FakeEvents]]:
    runs, events = FakeRuns(), FakeEvents()
    app.dependency_overrides[get_run_repository] = lambda: runs
    app.dependency_overrides[get_run_event_repository] = lambda: events
    app.dependency_overrides[get_stream_timing] = lambda: StreamTiming(poll_seconds=0, heartbeat_seconds=0.0, max_seconds=5)
    yield runs, events
    app.dependency_overrides.clear()


def _sse_messages(body: str) -> list[dict[str, str]]:
    messages = []
    for block in body.strip().split("\n\n"):
        fields: dict[str, str] = {}
        for line in block.splitlines():
            key, _, value = line.partition(":")
            fields[key or "comment"] = value.strip()
        messages.append(fields)
    return messages


# ── POST / GET runs ───────────────────────────────────────────


def test_start_run_queues_task_and_records_params(fakes: tuple[FakeRuns, FakeEvents]) -> None:
    runs, _ = fakes
    with patch(TASK) as apply_async:
        resp = client.post(BASE, json={"districts": ["Olaya", "Olaya", "KAFD"], "max_listings_per_district": 5})
    assert resp.status_code == 202
    data = resp.json()
    assert data["status"] == "queued"
    assert data["stream_url"] == f"{BASE}/{data['run_id']}/stream"
    assert runs.queued == [
        (data["run_id"], {"districts": ["Olaya", "KAFD"], "max_listings_per_district": 5, "use_mock_data": True}, True)
    ]
    assert apply_async.call_args.kwargs["task_id"] == data["run_id"]
    assert apply_async.call_args.kwargs["kwargs"]["use_mock_data"] is True


@pytest.mark.parametrize(
    "body",
    [{"districts": []}, {"districts": ["Olaya; DROP"]}, {"districts": ["Olaya"], "max_listings_per_district": 0}],
)
def test_start_run_rejects_invalid_body(fakes: tuple[FakeRuns, FakeEvents], body: dict[str, Any]) -> None:
    assert client.post(BASE, json=body).status_code == 422


def test_start_run_enforces_caps_from_settings(fakes: tuple[FakeRuns, FakeEvents]) -> None:
    too_many = [f"District_{chr(65 + i)}" for i in range(9)]
    assert client.post(BASE, json={"districts": too_many}).status_code == 400
    resp = client.post(BASE, json={"districts": ["Olaya"], "max_listings_per_district": 51})
    assert resp.status_code == 400
    assert "≤ 50" in resp.json()["detail"]


def test_start_run_queue_failure_marks_run_failed_and_503(fakes: tuple[FakeRuns, FakeEvents]) -> None:
    runs, _ = fakes
    with patch(TASK, side_effect=ConnectionError("redis down")):
        resp = client.post(BASE, json={"districts": ["Olaya"]})
    assert resp.status_code == 503
    assert runs.finished == [(runs.queued[0][0], "failed")]


def test_list_runs_empty_and_populated(fakes: tuple[FakeRuns, FakeEvents]) -> None:
    runs, _ = fakes
    assert client.get(BASE).json() == {"runs": []}
    runs.statuses = {"run-1": ["completed"], "run-2": ["running"]}
    data = client.get(BASE, params={"limit": 1}).json()
    assert [r["run_id"] for r in data["runs"]] == ["run-1"]
    assert data["runs"][0]["duration_seconds"] == 4.2


def test_get_run_detail_and_unknown_404(fakes: tuple[FakeRuns, FakeEvents]) -> None:
    runs, _ = fakes
    runs.statuses = {"run-1": ["completed"]}
    assert client.get(f"{BASE}/run-1").json()["report"] == "REPORT"
    resp = client.get(f"{BASE}/missing-run")
    assert resp.status_code == 404
    assert resp.json()["detail"] == "Run 'missing-run' not found"


def test_run_config_reports_caps_only(fakes: tuple[FakeRuns, FakeEvents]) -> None:
    assert client.get(f"{BASE}/config").json() == {"max_districts": 8, "max_listings_per_district": 50}


# ── events (polling) ──────────────────────────────────────────


def test_events_after_seq_and_finished_flag(fakes: tuple[FakeRuns, FakeEvents]) -> None:
    runs, events = fakes
    runs.statuses = {"run-1": ["completed"]}
    events.events = [_event(1, "run", "started"), _event(2, "sourcing_agent", "started")]
    data = client.get(f"{BASE}/run-1/events", params={"after_seq": 1}).json()
    assert data["finished"] is True
    assert [e["seq"] for e in data["events"]] == [2]


def test_events_unknown_run_404(fakes: tuple[FakeRuns, FakeEvents]) -> None:
    assert client.get(f"{BASE}/nope/events").status_code == 404


# ── SSE stream ────────────────────────────────────────────────


def test_stream_sends_events_in_order_and_ends_when_run_completes(fakes: tuple[FakeRuns, FakeEvents]) -> None:
    runs, events = fakes
    pending = [_event(1, "run", "started"), _event(2, "sourcing_agent", "started"),
               _event(3, "sourcing_agent", "completed"), _event(4, "run", "completed")]
    runs.statuses = {"run-1": ["running", "running", "running", "running", "completed"]}

    def release_one() -> None:  # one new event per poll cycle, like a live worker
        if pending:
            events.events.append(pending.pop(0))

    runs.on_get = release_one
    with client.stream("GET", f"{BASE}/run-1/stream") as resp:
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("text/event-stream")
        body = resp.read().decode()

    messages = _sse_messages(body)
    run_events = [m for m in messages if m.get("event") == "run_event"]
    assert [int(m["id"]) for m in run_events] == [1, 2, 3, 4]
    assert [json.loads(m["data"])["node"] for m in run_events] == ["run", "sourcing_agent", "sourcing_agent", "run"]
    assert messages[0] == {"retry": "3000"}
    assert messages[-1]["event"] == "end"
    assert json.loads(messages[-1]["data"]) == {"run_id": "run-1", "status": "completed"}
    assert any(m.get("comment") == "heartbeat" for m in messages)


def test_stream_resumes_from_last_event_id(fakes: tuple[FakeRuns, FakeEvents]) -> None:
    runs, events = fakes
    runs.statuses = {"run-1": ["completed"]}
    events.events = [_event(i, "run", "started") for i in (1, 2, 3)]
    with client.stream("GET", f"{BASE}/run-1/stream", headers={"Last-Event-ID": "2"}) as resp:
        body = resp.read().decode()
    ids = [int(m["id"]) for m in _sse_messages(body) if m.get("event") == "run_event"]
    assert ids == [3]
    assert events.after_seqs[0] == 2


def test_stream_of_finished_run_replays_everything_then_ends(fakes: tuple[FakeRuns, FakeEvents]) -> None:
    runs, events = fakes
    runs.statuses = {"run-1": ["failed"]}
    events.events = [_event(1, "run", "started"), _event(2, "run", "failed")]
    with client.stream("GET", f"{BASE}/run-1/stream") as resp:
        messages = _sse_messages(resp.read().decode())
    assert [m["event"] for m in messages if "event" in m] == ["run_event", "run_event", "end"]


def test_stream_unknown_run_404(fakes: tuple[FakeRuns, FakeEvents]) -> None:
    resp = client.get(f"{BASE}/nope/stream")
    assert resp.status_code == 404


def test_stream_stops_when_client_disconnects() -> None:
    import asyncio

    from src.api.run_stream import run_event_stream

    runs, events = FakeRuns({"run-1": ["running"]}), FakeEvents([_event(1, "run", "started")])
    checks = iter([False, True])

    async def collect() -> list[str]:
        async def is_disconnected() -> bool:
            return next(checks)
        return [chunk async for chunk in run_event_stream(
            "run-1", 0, runs, events, is_disconnected, StreamTiming(poll_seconds=0))]  # type: ignore[arg-type]

    chunks = asyncio.run(collect())
    assert len(chunks) == 2  # retry hint + the one event; no "end" because the client left
    assert "event: end" not in "".join(chunks)



def test_live_run_passes_use_mock_data_false_to_the_task(fakes: tuple[FakeRuns, FakeEvents]) -> None:
    runs, _ = fakes
    with patch(TASK) as apply_async:
        resp = client.post(BASE, json={"districts": ["Olaya"], "use_mock_data": False})
    assert resp.status_code == 202
    assert runs.queued[0][2] is False
    assert apply_async.call_args.kwargs["kwargs"]["use_mock_data"] is False


def test_live_run_without_brave_key_is_rejected_without_leaking_values(
    fakes: tuple[FakeRuns, FakeEvents], monkeypatch: pytest.MonkeyPatch
) -> None:
    from src.core.config import get_settings

    runs, _ = fakes
    monkeypatch.setattr(get_settings(), "brave_search_api_key", None)
    with patch(TASK) as apply_async:
        resp = client.post(BASE, json={"districts": ["Olaya"], "use_mock_data": False})
        demo = client.post(BASE, json={"districts": ["Olaya"], "use_mock_data": True})
    assert resp.status_code == 400
    assert "BRAVE_SEARCH_API_KEY" in resp.json()["detail"]
    assert "test-placeholder" not in resp.text
    assert demo.status_code == 202  # demo runs never need the search key
    assert apply_async.call_count == 1 and len(runs.queued) == 1


def test_runs_list_and_detail_expose_use_mock_data(fakes: tuple[FakeRuns, FakeEvents]) -> None:
    runs, _ = fakes
    runs.statuses = {"run-1": ["completed"]}
    assert client.get(BASE).json()["runs"][0]["use_mock_data"] is True
    assert client.get(f"{BASE}/run-1").json()["use_mock_data"] is True



def test_start_run_canonicalises_districts_and_rejects_unknown(fakes: tuple[FakeRuns, FakeEvents]) -> None:
    runs, _ = fakes
    with patch(TASK) as apply_async:
        ok = client.post(BASE, json={"districts": ["olaya", "Al_Malqa", "An_Nakheel", "Olaya"]})
        bad = client.post(BASE, json={"districts": ["Olaya", "Downtown"]})
    assert ok.status_code == 202
    assert runs.queued[0][1]["districts"] == ["Olaya", "Al_Malqa", "Al_Nakheel"]
    assert apply_async.call_args.kwargs["kwargs"]["districts"] == ["Olaya", "Al_Malqa", "Al_Nakheel"]
    assert bad.status_code == 400
    assert "Downtown" in bad.json()["detail"] and "Al_Nakheel" in bad.json()["detail"]


def test_run_detail_returns_funnel_for_no_data_runs(fakes: tuple[FakeRuns, FakeEvents]) -> None:
    runs, _ = fakes
    runs.statuses = {"run-1": ["completed_no_data"]}
    data = client.get(f"{BASE}/run-1").json()
    assert data["status"] == "completed_no_data"
    assert data["data_funnel"]["valid"] == 0
    assert data["data_funnel"]["dropped_by_reason"] == {"missing_price": 1, "missing_area": 3}
    assert client.get(BASE).json()["runs"][0]["status"] == "completed_no_data"


def test_stream_ends_for_completed_no_data(fakes: tuple[FakeRuns, FakeEvents]) -> None:
    runs, events = fakes
    runs.statuses = {"run-1": ["completed_no_data"]}
    events.events = [_event(1, "run", "started"), _event(2, "run", "completed")]
    with client.stream("GET", f"{BASE}/run-1/stream") as resp:
        messages = _sse_messages(resp.read().decode())
    assert messages[-1]["event"] == "end"
    assert json.loads(messages[-1]["data"])["status"] == "completed_no_data"
