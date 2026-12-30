"""Analyst Agent: deterministic district valuation (6E.3e).

The benchmark of a district is the median price/m² of its valid, non-outlier
listings — the latest stored snapshot of each listing in the run's data mode,
with this run's listings merged in (exactly what the dashboard shows once the
run is saved). A listing is undervalued when its discount vs that benchmark
is at least ``UNDERVALUED_DISCOUNT``, the district has at least
``OUTLIER_MIN_DISTRICT_LISTINGS`` listings and the listing is not a flagged
outlier. All of it lives in ``src.tools.quant_tools``; the LLM selects
nothing and may only write an optional commentary the report never uses.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict

from src.agents.analyst.prompts import build_commentary_prompt
from src.core import llm
from src.core.config import get_settings
from src.core.exceptions import DataLayerError
from src.core.logging_setup import get_logger
from src.core.state import AgentState, CleanedListing
from src.mcp_servers.postgres_server.analytics_repository import AnalyticsRepository
from src.tools.quant_tools import (
    DistrictBenchmark,
    PricePoint,
    district_benchmarks,
    latest_points,
    undervalued_ids,
)

logger = get_logger(__name__)


class RunValuation(BaseModel):
    """The analyst's result for one run.

    Attributes:
        benchmarks: District → benchmark (only districts with enough listings).
        undervalued_ids: This run's undervalued listings, largest discount first.
        threshold_pct: The ``UNDERVALUED_DISCOUNT`` used.
    """

    model_config = ConfigDict(frozen=True)

    benchmarks: dict[str, DistrictBenchmark]
    undervalued_ids: list[str]
    threshold_pct: float


def listing_point(listing: CleanedListing) -> PricePoint:
    """A cleaned listing as a valuation price point.

    Args:
        listing: A cleaned listing of this run.

    Returns:
        Its price point.
    """
    return PricePoint(
        listing_id=listing.listing_id,
        district=listing.district,
        price_per_sqm=listing.price_per_sqm,
        is_price_outlier=listing.is_price_outlier,
    )


def value_run(
    listings: list[CleanedListing],
    stored: list[PricePoint],
    min_listings: int,
    threshold_pct: float,
) -> RunValuation:
    """Benchmarks and undervalued listings for a run (pure, deterministic).

    Args:
        listings: The run's cleaned listings.
        stored: Latest stored price points of the run's districts.
        min_listings: ``OUTLIER_MIN_DISTRICT_LISTINGS``.
        threshold_pct: ``UNDERVALUED_DISCOUNT`` (percent).

    Returns:
        The run's valuation; same input → same output.
    """
    current = [listing_point(listing) for listing in listings if listing.price_per_sqm > 0]
    benchmarks = district_benchmarks(latest_points(stored, current), min_listings)
    return RunValuation(
        benchmarks=benchmarks,
        undervalued_ids=undervalued_ids(current, benchmarks, threshold_pct),
        threshold_pct=threshold_pct,
    )


async def stored_points(state: AgentState) -> list[PricePoint]:
    """Latest stored price points for the run's districts and data mode.

    Args:
        state: State with cleaned listings.

    Returns:
        The points; empty (benchmarks from this run only) when the
        database is unavailable.
    """
    districts = sorted({listing.district for listing in state.cleaned_listings} | set(state.districts))
    try:
        return await AnalyticsRepository().get_latest_price_points(districts, state.use_mock_data)
    except DataLayerError:
        logger.warning(
            "Stored listings unavailable — benchmarks use this run's listings only",
            exc_info=True,
            extra={"run_id": state.run_id},
        )
        return []


async def commentary(valuation: RunValuation, model: str, run_id: str) -> str:
    """Optional short LLM commentary on the computed valuation.

    Args:
        valuation: The run's valuation (the only facts the LLM gets).
        model: LiteLLM model id.
        run_id: For logs.

    Returns:
        The commentary, or "" if the call fails (the run goes on).
    """
    facts = {
        "benchmarks_sar_per_sqm": {d: b.model_dump() for d, b in valuation.benchmarks.items()},
        "undervalued_threshold_pct": valuation.threshold_pct,
        "undervalued_listing_ids": valuation.undervalued_ids,
    }
    try:
        response = await llm.acompletion(model=model, messages=build_commentary_prompt(facts), temperature=0.0)
    except Exception:
        logger.warning("Analyst commentary failed — skipped", exc_info=True, extra={"run_id": run_id})
        return ""
    return (response.choices[0].message.content or "").strip()


async def analyst_node(state: AgentState) -> dict[str, Any]:
    """Execute the Analyst Agent node (deterministic valuation).

    Args:
        state: AgentState with cleaned_listings populated.

    Returns:
        Partial state update: benchmarks with listing counts, threshold,
        undervalued ids and the optional commentary.
    """
    if not state.cleaned_listings:
        return {"current_phase": "analysis_skipped", "analysis_summary": ""}
    settings = get_settings()
    valuation = value_run(
        state.cleaned_listings,
        await stored_points(state),
        settings.outlier_min_district_listings,
        settings.undervalued_discount,
    )
    summary = (
        await commentary(valuation, settings.litellm_model, state.run_id) if settings.analyst_commentary else ""
    )
    logger.info(
        "Analyst agent completed",
        extra={
            "run_id": state.run_id,
            "benchmarks": len(valuation.benchmarks),
            "undervalued_count": len(valuation.undervalued_ids),
            "commentary": bool(summary),
        },
    )
    return {
        "district_benchmarks": {d: b.median_price_per_sqm for d, b in valuation.benchmarks.items()},
        "benchmark_listing_counts": {d: b.listing_count for d, b in valuation.benchmarks.items()},
        "undervalued_threshold_pct": valuation.threshold_pct,
        "undervalued_listing_ids": valuation.undervalued_ids,
        "analysis_summary": summary,
        "current_phase": "analysis_complete",
    }
