"""Implements the Sourcing Agent responsible for raw listing extraction."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from litellm.exceptions import RateLimitError, ServiceUnavailableError
from pydantic import ValidationError

from src.agents.sourcing.prompts import (
    SOURCING_TOOLS,
    USE_SEARCH_TOOL_REMINDER,
    build_sourcing_prompt,
)
from src.agents.sourcing.report import SourcingReport
from src.core import llm
from src.core.config import get_settings
from src.core.districts import ANALYZE_FALLBACK_DISTRICTS, canonical_district
from src.core.exceptions import IngestionError
from src.core.logging_setup import get_logger
from src.core.state import AgentState, RawListing
from src.mcp_servers.search_server.server import app as search_app

logger = get_logger(__name__)

_MAX_LLM_ATTEMPTS = 4
_DEFAULT_RESULT_COUNTS: dict[str, int] = {"search_real_estate": 10, "search_market_news": 5}

_ID_SEGMENT = re.compile(r"[A-Za-z0-9-]*\d[A-Za-z0-9-]*")


def derive_listing_id(listing_id: str | None, source_url: str | None) -> str | None:
    """Return a real listing id, never a URL.

    Live sources often echo the URL as the id. A URL (or missing id) is
    replaced by a stable id from the URL: the last path segment that
    contains a digit, prefixed by the site (``aqar.sa/…/6182933`` →
    ``AQAR-6182933``), else a short hash of the URL.

    Args:
        listing_id: Id as provided by the source or LLM.
        source_url: Listing URL, if any.

    Returns:
        A non-URL id, or None if neither input is usable.
    """
    candidate = (listing_id or "").strip()
    if candidate and "://" not in candidate and "/" not in candidate:
        return candidate
    url = source_url or (candidate if "://" in candidate else "")
    if not url:
        return None
    parsed = urlparse(url)
    site = (parsed.hostname or "web").removeprefix("www.").split(".")[0].upper()
    segments = [segment for segment in parsed.path.split("/") if segment]
    for segment in reversed(segments):
        match = _ID_SEGMENT.search(segment.rsplit(".", 1)[0])
        if match:
            return f"{site}-{match.group(0).strip('-')}"
    return f"{site}-{hashlib.sha1(url.encode('utf-8')).hexdigest()[:10]}"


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


async def _execute_search_tool(
    tool_name: str,
    tool_args: dict[str, Any],
    report: SourcingReport | None = None,
) -> str:
    """Execute a search tool call against the live Brave Search API.

    Only live runs reach the tool loop; demo runs use the mock fast-path in
    ``sourcing_node`` and never call tools. Every call is recorded in
    ``report``: results count, or the error when the search raised.

    Args:
        tool_name: Name of the tool to execute.
        tool_args: Tool arguments from LLM tool call.
        report: Sourcing report to record the call in, if any.

    Returns:
        JSON string of search results (empty list on failure or unknown tool).
    """
    from src.mcp_servers.search_server.server import _brave_search

    query = str(tool_args.get("query", ""))
    if tool_name not in _DEFAULT_RESULT_COUNTS:
        logger.warning("Unknown search tool requested", extra={"tool_name": tool_name})
        if report is not None:
            report.record_search(tool_name, query, 0, f"unknown tool '{tool_name}'")
        return json.dumps([])
    count = tool_args.get("count", _DEFAULT_RESULT_COUNTS[tool_name])
    try:
        logger.info("Live search tool call", extra={"tool": tool_name, "query": query, "count": count})
        results = await _brave_search(query, count)
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
        logger.error("Live search tool failed", exc_info=True, extra={"tool": tool_name, "query": query})
        if report is not None:
            report.record_search(tool_name, query, 0, error)
        return json.dumps([])
    logger.info("Live search results", extra={"tool": tool_name, "query": query, "results": len(results)})
    if report is not None:
        report.record_search(tool_name, query, len(results))
    return json.dumps(results)


def _strip_code_fences(content: str) -> str:
    """Remove surrounding Markdown code fences from an LLM response.

    Args:
        content: Raw LLM response text, possibly fenced with ```json ... ```.

    Returns:
        The content with leading/trailing code fences removed.
    """
    stripped = content.strip()
    if stripped.startswith("```"):
        stripped = stripped.split("\n", 1)[-1]
        if stripped.endswith("```"):
            stripped = stripped[: -len("```")]
    return stripped.strip()


def _parse_raw_listings(content: str) -> list[RawListing]:
    """Parse LLM response content into validated RawListing objects.

    Args:
        content: Final LLM response content, expected to be a JSON list.

    Returns:
        List of successfully validated RawListing instances. Items that
        fail validation are logged and skipped — partial results are
        acceptable for sourcing.
    """
    raw_listings: list[RawListing] = []
    items = _extract_json_from_response(content)

    if not items:
        logger.warning(
            "Sourcing: no listings extracted from LLM response",
            extra={"content_preview": content[:300]},
        )
        return raw_listings

    for item in items:
        try:
            item.setdefault("scraped_at", datetime.now(timezone.utc).isoformat())
            item["listing_id"] = derive_listing_id(item.get("listing_id"), item.get("source_url"))
            raw_listings.append(RawListing(**item))
        except (ValidationError, TypeError, AttributeError) as exc:
            logger.warning("Skipping invalid raw listing", extra={"error": str(exc)})
    return raw_listings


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


async def _complete(model: str, messages: list[dict[str, Any]], **params: Any) -> Any:
    """One LLM call with retries on rate limits and provider outages.

    Args:
        model: LiteLLM model identifier.
        messages: Conversation so far.
        **params: Extra completion kwargs (tools, tool_choice).

    Returns:
        The first choice's message.

    Raises:
        IngestionError: If the model returned no choices.
        RateLimitError | ServiceUnavailableError: After the last retry.
    """
    for attempt in range(_MAX_LLM_ATTEMPTS):
        try:
            response = await llm.acompletion(model=model, messages=messages, temperature=0.1, **params)
            break
        except (RateLimitError, ServiceUnavailableError) as exc:
            if attempt == _MAX_LLM_ATTEMPTS - 1:
                logger.error("Sourcing LLM failed after all retries", extra={"attempts": _MAX_LLM_ATTEMPTS})
                raise
            wait = 20 * (attempt + 1)  # 20s, 40s, 60s
            logger.warning("Sourcing LLM unavailable — retrying", extra={"attempt": attempt + 1, "wait_seconds": wait, "error": str(exc)[:100]})
            await asyncio.sleep(wait)
    if not response.choices:
        raise IngestionError("The LLM returned an empty response")
    return response.choices[0].message


async def _request_tool_calls(
    messages: list[dict[str, Any]], model: str, report: SourcingReport
) -> Any:
    """Ask the model to search; insist once if it answers without a tool call.

    Args:
        messages: Conversation so far (the reminder is appended on retry).
        model: LiteLLM model identifier.
        report: Sourcing report (``tool_skips`` is updated).

    Returns:
        The assistant message that contains tool calls.

    Raises:
        IngestionError: If the model answers without a tool call twice.
    """
    message = await _complete(model, messages, tools=SOURCING_TOOLS, tool_choice="auto")
    for attempt in (1, 2):
        if getattr(message, "tool_calls", None):
            return message
        report.tool_skips += 1
        logger.warning("Sourcing model answered without calling a tool", extra={"attempt": attempt, "content_preview": (message.content or "")[:200]})
        if attempt == 2:
            break
        messages.append({"role": "assistant", "content": message.content or ""})
        messages.append({"role": "user", "content": USE_SEARCH_TOOL_REMINDER})
        message = await _complete(model, messages, tools=SOURCING_TOOLS, tool_choice="auto")
    raise IngestionError("The model answered twice without calling the search tool, so no search was made")


async def _run_tool_call_loop(
    messages: list[dict[str, Any]],
    settings_model: str,
    report: SourcingReport | None = None,
) -> str:
    """Have the model search, run its searches, and return its final answer.

    Args:
        messages: The initial messages array for the LLM call.
        settings_model: The LiteLLM model identifier to use.
        report: Sourcing report to fill in (a throwaway one if None).

    Returns:
        The final response content — "[]" without a final LLM call when the
        searches returned no results.

    Raises:
        IngestionError: If the model never calls a tool, or every search failed.
    """
    report = report if report is not None else SourcingReport()
    message = await _request_tool_calls(messages, settings_model, report)
    messages.append(message.model_dump())
    for tool_call in message.tool_calls:
        report.tool_calls += 1
        try:
            tool_args = json.loads(tool_call.function.arguments)
        except (json.JSONDecodeError, TypeError, ValueError):
            tool_args = {}
        result = await _execute_search_tool(tool_call.function.name, tool_args, report)
        messages.append({"role": "tool", "tool_call_id": tool_call.id, "content": result})
    if report.all_searches_failed:
        raise IngestionError(f"All {len(report.queries)} searches failed — first error: {report.first_error}")
    if report.results_total == 0:
        logger.warning("Searches returned 0 results — skipping the final LLM call", extra={"queries": len(report.queries)})
        return "[]"
    final_message = await _complete(settings_model, messages)
    return getattr(final_message, "content", None) or ""


def _extract_json_from_response(text: str) -> list:
    """Extract JSON array from LLM response text.

    Handles three cases:
    1. Pure JSON array: [...]
    2. JSON embedded in markdown: ```json\n[...]\n```
    3. JSON embedded in prose: "Here are the listings: [...]"

    Args:
        text: Raw LLM response text.

    Returns:
        Parsed list or empty list if extraction fails.
    """
    if not text or not text.strip():
        return []

    # Case 1: Try direct JSON parse first
    try:
        result = json.loads(text.strip())
        if isinstance(result, list):
            return result
        if isinstance(result, dict) and 'listings' in result:
            return result['listings']
    except (json.JSONDecodeError, ValueError):
        pass

    # Case 2: Extract from markdown code blocks
    import re
    code_block = re.search(
        r'```(?:json)?\s*(\[.*?\])\s*```',
        text,
        re.DOTALL
    )
    if code_block:
        try:
            result = json.loads(code_block.group(1))
            if isinstance(result, list):
                return result
        except (json.JSONDecodeError, ValueError):
            pass

    # Case 3: Find first [ to last ] in the text
    start = text.find('[')
    end = text.rfind(']')
    if start != -1 and end != -1 and end > start:
        try:
            result = json.loads(text[start:end + 1])
            if isinstance(result, list):
                return result
        except (json.JSONDecodeError, ValueError):
            pass

    logger.warning(
        "Could not extract JSON from sourcing response",
        extra={"content_preview": text[:200]}
    )
    return []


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
    """Log the sourcing report summary at INFO (WARNING when empty or failed).

    Args:
        run_id: Run identifier.
        report: The finished report.
    """
    level = logging.INFO if report.outcome == "ok" else logging.WARNING
    logger.log(
        level,
        "Sourcing agent finished: outcome=%s tool_calls=%d results=%d search_errors=%d parsed=%d kept=%d",
        report.outcome, report.tool_calls, report.results_total, report.search_errors,
        report.items_parsed, report.items_kept,
        extra={"run_id": run_id, "reason": report.reason},
    )


async def _source_live(districts: list[str], cap: int, run_id: str, model: str) -> dict[str, Any]:
    """Live run: the model searches Brave, then extracts listings from the results.

    Args:
        districts: Canonical districts of the run.
        cap: Listings per district.
        run_id: Run identifier.
        model: LiteLLM model identifier.

    Returns:
        Partial state update; ``sourcing_failed`` (never an empty success)
        when the model would not search or every search failed.
    """
    report = SourcingReport()
    try:
        content = await _run_tool_call_loop(build_sourcing_prompt(districts, cap), model, report)
        parsed = _parse_raw_listings(content)
        raw_listings = cap_per_district(parsed, cap)
    except IngestionError as exc:
        logger.error("Sourcing agent failed", exc_info=True, extra={"run_id": run_id})
        return _sourcing_failed(run_id, report, exc.message)
    except Exception as exc:
        logger.error("Sourcing agent failed unexpectedly", exc_info=True, extra={"run_id": run_id})
        return _sourcing_failed(run_id, report, f"{type(exc).__name__}: {exc}")
    report.finish(len(parsed), len(raw_listings))
    _log_report(run_id, report)
    return {"raw_listings": raw_listings, "current_phase": "sourcing_complete", "sourcing_report": report.to_payload()}


async def sourcing_node(state: AgentState) -> dict[str, Any]:
    """Execute the Sourcing Agent node in the LangGraph graph.

    Demo runs read the mock dataset; live runs let the model search Brave
    for each selected district. Either way the update carries a
    ``sourcing_report`` describing what was searched and found.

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
    return await _source_live(districts, cap, state.run_id, settings.litellm_model)
