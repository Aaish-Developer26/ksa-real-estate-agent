"""Pydantic v2 request/response models for the ``/api/v1/runs`` router."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, StringConstraints

RunStatus = Literal["queued", "running", "completed", "completed_no_data", "failed"]
DropReason = Literal[
    "non_listing_url",
    "missing_price",
    "missing_area",
    "implausible_area",
    "implausible_price_per_sqm",
    "unknown_district",
    "out_of_scope",
    "failed_validation",
]
EventStatus = Literal["started", "completed", "failed"]
DistrictName = Annotated[str, StringConstraints(pattern=r"^[A-Za-z][A-Za-z_]{1,63}$")]


class RunCreateRequest(BaseModel):
    """Body for POST /api/v1/runs. Caps are enforced from settings."""

    districts: list[DistrictName] = Field(min_length=1, description="Riyadh districts to analyse")
    max_listings_per_district: int = Field(default=10, ge=1)
    use_mock_data: bool = Field(
        default=True,
        description="True = demo (mock listings, still calls the LLM); False = live Brave search",
    )


class RunCreatedResponse(BaseModel):
    """Response for POST /api/v1/runs."""

    run_id: str
    status: Literal["queued"] = "queued"
    stream_url: str
    events_url: str


class RunSummary(BaseModel):
    """One run in the recent-runs list."""

    run_id: str
    status: RunStatus
    use_mock_data: bool = Field(description="Data mode of the run: True = demo, False = live")
    created_at: datetime | None
    started_at: datetime | None
    completed_at: datetime | None
    duration_seconds: float | None = Field(description="completed_at − (started_at or created_at)")
    total_listings: int
    params: dict[str, Any] = Field(description="Request parameters recorded at submission")
    step_durations: dict[str, float] | None = Field(
        default=None, description="Seconds per pipeline step (graph node), recorded when the run finishes"
    )


class RunListResponse(BaseModel):
    """Response for GET /api/v1/runs."""

    runs: list[RunSummary]


class DataFunnel(BaseModel):
    """Cleaning funnel for one run: found → valid, with dropped counts by reason."""

    found: int = Field(ge=0)
    valid: int = Field(ge=0)
    dropped: int = Field(ge=0)
    dropped_by_reason: dict[DropReason, int]
    flagged_outliers: int = Field(default=0, ge=0, description="Valid listings flagged as price/m² outliers (kept)")


class RunDetail(RunSummary):
    """Response for GET /api/v1/runs/{run_id}."""

    report: str | None = Field(description="Full report text once the run has finished")
    data_funnel: DataFunnel | None = Field(default=None, description="Recorded by the cleaning step")


class RunEvent(BaseModel):
    """One agent progress event."""

    seq: int
    node: str = Field(description="Graph node (sourcing_agent, …) or 'run'")
    status: EventStatus
    message: str | None
    payload: dict[str, Any] = Field(description="Key counts: raw, cleaned, undervalued, flags, errors")
    created_at: datetime


class RunEventsResponse(BaseModel):
    """Response for GET /api/v1/runs/{run_id}/events (polling fallback)."""

    run_id: str
    status: RunStatus
    finished: bool
    events: list[RunEvent]


class RunConfigResponse(BaseModel):
    """Response for GET /api/v1/runs/config: form caps."""

    max_districts: int
    max_listings_per_district: int
