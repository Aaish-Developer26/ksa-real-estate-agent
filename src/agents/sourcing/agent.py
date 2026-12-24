"""Sourcing Agent: raw listings for the run's districts.

Demo runs read the mock dataset. Live runs search public search-result
snippets (Brave Search API) and build listings deterministically from each
result's URL, title and snippet — no listing page is fetched and no LLM is
called (see ``live``, ``portals`` and ``extraction``).
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from src.agents.sourcing.live import search_listings, summarise
from src.agents.sourcing.report import SourcingReport
from src.core.config import get_settings
from src.core.districts import ANALYZE_FALLBACK_DISTRICTS, canonical_district
from src.core.exceptions import IngestionError
from src.core.logging_setup import get_logger
from src.core.state import AgentState, RawListing

logger = get_logger(__name__)


def cap_per_district(
    listings: list[RawListing], max_per_district: int, scope: list[str] | None = None
) -> list[RawListing]:
    """Keep at most ``max_per_district`` listings per canonical district.

    With ``scope`` (demo runs) only listings in those districts are kept,
    like a per-district query. Without it (live results) listings whose
    location is unknown or outside the run are kept uncapped so cleaning
    can drop them with an explicit reason.

    Args:
        listings: Raw listings in source order.
        max_per_district: Cap per district.
        scope: Districts to restrict to, or None.

    Returns:
        The kept listings, source order preserved.
    """
    kept: list[RawListing] = []
    per_district: dict[str, int] = {}
    for listing in listings:
        district = canonical_district(listing.raw_location)
        if scope is not None and district not in scope:
            continue
        if district is not None:
            if per_district.get(district, 0) >= max_per_district:
                continue
            per_district[district] = per_district.get(district, 0) + 1
        kept.append(listing)
    return kept


def _load_mock_raw_listings() -> list[RawListing]:
    """Load raw listings directly from the local mock dataset, bypassing the LLM.

    Used as a fast-path in development so the pipeline doesn't depend
    on the LLM reliably echoing back structured JSON for data that is
    already structured.

    Returns:
        List of successfully validated RawListing instances. Invalid
        records are logged and skipped.
    """
    mock_path = (
        Path(__file__).parent.parent.parent.parent
        / "data"
        / "mock"
        / "riyadh_listings.json"
    )
    with mock_path.open(encoding="utf-8") as handle:
        data: dict[str, Any] = json.load(handle)

    raw_listings: list[RawListing] = []
    for listing_dict in data["listings"]:
        try:
            raw_listings.append(RawListing(**listing_dict))
        except (ValidationError, TypeError) as exc:
            logger.warning("Skipping invalid mock listing", extra={"error": str(exc)})
    return raw_listings


def _source_demo(districts: list[str], cap: int, run_id: str) -> dict[str, Any]:
    """Demo run: listings from the mock dataset, scoped and capped.

    Args:
        districts: Canonical districts of the run.
        cap: Listings per district.
        run_id: Run identifier (for logs).

    Returns:
        Partial state update for a completed sourcing step.
    """
    all_listings = _load_mock_raw_listings()
    raw_listings = cap_per_district(all_listings, cap, scope=districts)
    report = SourcingReport(mode="demo", items_parsed=len(all_listings), items_kept=len(raw_listings))
    if not raw_listings:
        report.outcome, report.reason = "no_results", "the mock dataset has no listings for the selected districts"
    logger.info("Mock data fast-path", extra={"run_id": run_id, "districts": districts, "cap": cap, "listing_count": len(raw_listings)})
    return {"raw_listings": raw_listings, "current_phase": "sourcing_complete", "errors": [], "sourcing_report": report.to_payload()}


def _sourcing_failed(run_id: str, report: SourcingReport, message: str) -> dict[str, Any]:
    """Partial state update for a failed sourcing step.

    Args:
        run_id: Run identifier.
        report: Sourcing report so far (marked failed here).
        message: Plain-language failure reason.

    Returns:
        State update with ``sourcing_failed``, the error and the report.
    """
    return {
        "current_phase": "sourcing_failed",
        "errors": [{"phase": "sourcing", "error": message, "run_id": run_id}],
        "sourcing_report": report.fail(message).to_payload(),
    }


def _log_report(run_id: str, report: SourcingReport) -> None:
    """Log the sourcing summary at INFO (WARNING when empty or failed).

    Args:
        run_id: Run identifier.
        report: The finished report.
    """
    level = logging.INFO if report.outcome == "ok" else logging.WARNING
    logger.log(
        level,
        "Sourcing agent finished: outcome=%s queries=%d/%d results=%d search_errors=%d kept=%d llm_calls=0",
        report.outcome, len(report.queries), report.query_budget, report.results_total,
        report.search_errors, report.items_kept,
        extra={"run_id": run_id, "reason": report.reason, "portals": summarise(report), "dropped": report.dropped},
    )


async def _source_live(districts: list[str], cap: int, run_id: str, budget: int) -> dict[str, Any]:
    """Live run: search snippets per portal, keep usable single listings.

    Args:
        districts: Canonical districts of the run.
        cap: Usable listings wanted per district.
        run_id: Run identifier.
        budget: Search queries allowed per district.

    Returns:
        Partial state update; ``sourcing_failed`` (never an empty success)
        when every search failed.
    """
    from src.mcp_servers.search_server.server import _brave_search

    report = SourcingReport()
    try:
        raw_listings = await search_listings(districts, cap, budget, _brave_search, report)
        if report.all_searches_failed:
            raise IngestionError(f"All {len(report.queries)} searches failed — first error: {report.first_error}")
    except IngestionError as exc:
        logger.error("Sourcing agent failed", exc_info=True, extra={"run_id": run_id})
        return _sourcing_failed(run_id, report, exc.message)
    except Exception as exc:
        logger.error("Sourcing agent failed unexpectedly", exc_info=True, extra={"run_id": run_id})
        return _sourcing_failed(run_id, report, f"{type(exc).__name__}: {exc}")
    report.finish(len(raw_listings))
    _log_report(run_id, report)
    return {"raw_listings": raw_listings, "current_phase": "sourcing_complete", "sourcing_report": report.to_payload()}


async def sourcing_node(state: AgentState) -> dict[str, Any]:
    """Execute the Sourcing Agent node in the LangGraph graph.

    Demo runs read the mock dataset; live runs search snippets for each
    selected district. Either way the update carries a ``sourcing_report``
    describing what was searched and found.

    Args:
        state: Current AgentState containing pipeline metadata.

    Returns:
        Partial state update with raw_listings, current_phase and sourcing_report.
    """
    logger.info("Sourcing agent started", extra={"run_id": state.run_id, "current_phase": state.current_phase})
    # Run parameters (POST /api/v1/runs) travel in graph state; /analyze may omit districts.
    districts = state.districts or ANALYZE_FALLBACK_DISTRICTS
    cap = state.max_listings_per_district
    if state.use_mock_data:
        return _source_demo(districts, cap, state.run_id)

    settings = get_settings()
    missing = settings.missing_for_live_runs()
    if missing:
        logger.error("Sourcing agent cannot run live", extra={"run_id": state.run_id, "missing": missing})
        return _sourcing_failed(state.run_id, SourcingReport(), f"Live sourcing needs {', '.join(missing)}")
    return await _source_live(districts, cap, state.run_id, settings.max_search_queries_per_district)
