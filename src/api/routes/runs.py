"""Pipeline run endpoints: start runs, list them, and follow their progress (SSE)."""

from __future__ import annotations

import uuid
from contextlib import AbstractContextManager
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Path, Query, Request, status
from fastapi.responses import StreamingResponse

from src.api.dependencies import get_run_event_repository, get_run_repository
from src.api.errors import endpoint_scope
from src.api.run_stream import StreamTiming, run_event_stream
from src.api.schemas.runs import (
    RunConfigResponse,
    RunCreatedResponse,
    RunCreateRequest,
    RunDetail,
    RunEvent,
    RunEventsResponse,
    RunListResponse,
    RunSummary,
)
from src.core.config import get_settings
from src.core.districts import CANONICAL_DISTRICTS, canonical_district
from src.core.exceptions import InvalidQueryError, ResourceNotFoundError, TaskQueueError
from src.core.logging_setup import get_logger
from src.mcp_servers.postgres_server.run_repository import (
    TERMINAL_RUN_STATUSES,
    RunEventRepository,
    RunRepository,
)

logger = get_logger(__name__)
router = APIRouter(prefix="/api/v1/runs", tags=["runs"])

MAX_RUNS_LISTED = 50

Runs = Annotated[RunRepository, Depends(get_run_repository)]
Events = Annotated[RunEventRepository, Depends(get_run_event_repository)]
RunIdParam = Annotated[str, Path(pattern=r"^[A-Za-z0-9-]{1,64}$", description="Run id (uuid)")]


def get_stream_timing() -> StreamTiming:
    """SSE poll/heartbeat cadence (overridden in tests).

    Returns:
        Default stream timing.
    """
    return StreamTiming()


def _scope(endpoint: str, params: dict[str, Any]) -> AbstractContextManager[None]:
    """Shared request logging / error mapping bound to this router's logger.

    Args:
        endpoint: Endpoint name for structured logs.
        params: Validated parameters for structured logs.

    Returns:
        The context manager from ``src.api.errors.endpoint_scope``.
    """
    return endpoint_scope(logger, endpoint, params)


async def _require_run(runs: RunRepository, run_id: str) -> dict[str, Any]:
    """Fetch a run or raise 404.

    Args:
        runs: Run repository.
        run_id: Run identifier.

    Returns:
        The run dict.

    Raises:
        ResourceNotFoundError: If the run does not exist.
    """
    run = await runs.get_run(run_id)
    if run is None:
        raise ResourceNotFoundError(f"Run '{run_id}' not found", context={"run_id": run_id})
    return run


def _validated_params(request: RunCreateRequest) -> dict[str, Any]:
    """Apply settings caps and normalise the request.

    Args:
        request: Incoming run request.

    Returns:
        Parameters to record with the run and pass to the task.

    Raises:
        InvalidQueryError: If a cap is exceeded, or a live run lacks its
            search key (the variable is named; its value never is).
    """
    settings = get_settings()
    canonical = [canonical_district(name) for name in request.districts]
    unknown = [name for name, match in zip(request.districts, canonical) if match is None]
    if unknown:
        raise InvalidQueryError(
            f"Unknown district(s): {', '.join(unknown)}. Known: {', '.join(CANONICAL_DISTRICTS)}",
            context={"unknown": ",".join(unknown)},
        )
    missing = [] if request.use_mock_data else settings.missing_for_live_runs()
    if missing:
        raise InvalidQueryError(
            f"Live runs need {', '.join(missing)}; set it or start a Demo run",
            context={"missing": ",".join(missing)},
        )
    districts = list(dict.fromkeys(name for name in canonical if name is not None))
    if len(districts) > settings.run_max_districts:
        raise InvalidQueryError(
            f"At most {settings.run_max_districts} districts per run",
            context={"requested": str(len(districts))},
        )
    if request.max_listings_per_district > settings.run_max_listings_per_district:
        raise InvalidQueryError(
            f"max_listings_per_district must be ≤ {settings.run_max_listings_per_district}",
            context={"requested": str(request.max_listings_per_district)},
        )
    return {
        "districts": districts,
        "max_listings_per_district": request.max_listings_per_district,
        "use_mock_data": request.use_mock_data,
    }


@router.get("/config", response_model=RunConfigResponse)
async def get_run_config() -> RunConfigResponse:
    """Run form caps from settings.

    Returns:
        RunConfigResponse with the district and listings caps.
    """
    with _scope("run_config", {}):
        settings = get_settings()
        return RunConfigResponse(
            max_districts=settings.run_max_districts,
            max_listings_per_district=settings.run_max_listings_per_district,
        )


@router.post("", response_model=RunCreatedResponse, status_code=status.HTTP_202_ACCEPTED)
async def start_run(body: RunCreateRequest, runs: Runs) -> RunCreatedResponse:
    """Queue a pipeline run (same Celery task as POST /analyze).

    Args:
        body: Districts, listings per district and requested mode.
        runs: Injected run repository.

    Returns:
        RunCreatedResponse with the new run id and progress URLs.
    """
    from src.workers.tasks import run_analysis_pipeline

    with _scope("start_run", body.model_dump()):
        params = _validated_params(body)
        run_id = str(uuid.uuid4())
        await runs.create_queued_run(run_id, params, body.use_mock_data)
        try:
            run_analysis_pipeline.apply_async(
                kwargs={
                    "run_id": run_id,
                    "districts": params["districts"],
                    "max_listings_per_district": params["max_listings_per_district"],
                    "use_mock_data": body.use_mock_data,
                },
                task_id=run_id,
            )
        except Exception as exc:
            await runs.finish_run(run_id, "failed", f"Could not queue run: {exc}", 0)
            raise TaskQueueError("Task queue is unavailable", context={"run_id": run_id}) from exc
        logger.info("Run queued", extra={"run_id": run_id, "districts": params["districts"]})
        base = f"{router.prefix}/{run_id}"
        return RunCreatedResponse(run_id=run_id, stream_url=f"{base}/stream", events_url=f"{base}/events")


@router.get("", response_model=RunListResponse)
async def list_runs(
    runs: Runs, limit: Annotated[int, Query(ge=1, le=MAX_RUNS_LISTED)] = 20
) -> RunListResponse:
    """Most recent runs with status and duration.

    Args:
        runs: Injected run repository.
        limit: Maximum runs (1–50, default 20).

    Returns:
        RunListResponse, newest first.
    """
    with _scope("list_runs", {"limit": limit}):
        return RunListResponse(runs=[RunSummary.model_validate(r) for r in await runs.list_runs(limit)])


@router.get("/{run_id}", response_model=RunDetail)
async def get_run(run_id: RunIdParam, runs: Runs) -> RunDetail:
    """Run status, timings and (once finished) the full report.

    Args:
        run_id: Run identifier.
        runs: Injected run repository.

    Returns:
        RunDetail; 404 if unknown.
    """
    with _scope("get_run", {"run_id": run_id}):
        return RunDetail.model_validate(await _require_run(runs, run_id))


@router.get("/{run_id}/events", response_model=RunEventsResponse)
async def list_run_events(
    run_id: RunIdParam,
    runs: Runs,
    events: Events,
    after_seq: Annotated[int, Query(ge=0)] = 0,
) -> RunEventsResponse:
    """Events after ``after_seq`` (polling fallback for the SSE stream).

    Args:
        run_id: Run identifier.
        runs: Injected run repository.
        events: Injected event repository.
        after_seq: Return events with a greater sequence number.

    Returns:
        RunEventsResponse with ``finished`` once the run is terminal.
    """
    with _scope("list_run_events", {"run_id": run_id, "after_seq": after_seq}):
        run = await _require_run(runs, run_id)  # status first: see run_event_stream
        rows = await events.list_events(run_id, after_seq)
        return RunEventsResponse(
            run_id=run_id,
            status=run["status"],
            finished=run["status"] in TERMINAL_RUN_STATUSES,
            events=[RunEvent.model_validate(row) for row in rows],
        )


def _resume_point(after_seq: int, last_event_id: str | None) -> int:
    """Resume after the later of ``after_seq`` and a valid Last-Event-ID.

    Args:
        after_seq: Query parameter.
        last_event_id: Header sent by EventSource on reconnect.

    Returns:
        Sequence number to resume after.
    """
    if last_event_id is not None and last_event_id.strip().isdigit():
        return max(after_seq, int(last_event_id.strip()))
    return after_seq


@router.get("/{run_id}/stream")
async def stream_run_events(
    request: Request,
    run_id: RunIdParam,
    runs: Runs,
    events: Events,
    timing: Annotated[StreamTiming, Depends(get_stream_timing)],
    after_seq: Annotated[int, Query(ge=0)] = 0,
    last_event_id: Annotated[str | None, Header(alias="Last-Event-ID")] = None,
) -> StreamingResponse:
    """Server-Sent Events stream of run progress.

    Sends ``run_event`` messages (id = seq) as they are written, a
    heartbeat comment every 15 s, and an ``end`` event once the run is
    finished. Honours ``Last-Event-ID`` on reconnect.

    Args:
        request: Used to detect client disconnects.
        run_id: Run identifier.
        runs: Injected run repository.
        events: Injected event repository.
        timing: Poll / heartbeat cadence.
        after_seq: Resume after this sequence number.
        last_event_id: Resume point sent by the browser on reconnect.

    Returns:
        A ``text/event-stream`` response; 404 if the run is unknown.
    """
    resume = _resume_point(after_seq, last_event_id)
    with _scope("stream_run_events", {"run_id": run_id, "after_seq": resume}):
        await _require_run(runs, run_id)
        stream = run_event_stream(run_id, resume, runs, events, request.is_disconnected, timing)
        return StreamingResponse(
            stream,
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"},
        )
