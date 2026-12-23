"""Implements the Sourcing Agent responsible for raw listing extraction."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import litellm
from pydantic import ValidationError

from src.agents.sourcing.prompts import SOURCING_TOOLS, build_sourcing_prompt
from src.core.config import get_settings
from src.core.districts import ANALYZE_FALLBACK_DISTRICTS, canonical_district
from src.core.exceptions import IngestionError
from src.core.logging_setup import get_logger
from src.core.state import AgentState, RawListing
from src.mcp_servers.search_server.server import app as search_app

logger = get_logger(__name__)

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
) -> str:
    """Execute a search tool call against the live Brave Search API.

    Only live runs reach the tool loop; demo runs use the mock fast-path in
    ``sourcing_node`` and never call tools.

    Args:
        tool_name: Name of the tool to execute.
        tool_args: Tool arguments from LLM tool call.

    Returns:
        JSON string of search results (empty list on failure or unknown tool).
    """
    from src.mcp_servers.search_server.server import _brave_search

    default_counts = {"search_real_estate": 10, "search_market_news": 5}
    if tool_name not in default_counts:
        logger.warning("Unknown search tool requested", extra={"tool_name": tool_name})
        return json.dumps([])
    query = tool_args.get("query", "")
    count = tool_args.get("count", default_counts[tool_name])
    try:
        logger.debug("Live search tool call", extra={"tool": tool_name, "query": query, "count": count})
        return json.dumps(await _brave_search(query, count))
    except Exception:
        logger.error("Live search tool failed", exc_info=True, extra={"tool": tool_name})
        return json.dumps([])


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


async def _run_tool_call_loop(
    messages: list[dict[str, Any]], settings_model: str
) -> str:
    """Call LiteLLM, execute any requested tool calls, and return final content.

    Args:
        messages: The initial messages array for the LLM call.
        settings_model: The LiteLLM model identifier to use.

    Returns:
        The final response content string after any tool-call round trip.
    """
    from litellm.exceptions import (
        RateLimitError,
        ServiceUnavailableError,
    )

    MAX_RETRIES = 4
    try:
        response = None
        for attempt in range(MAX_RETRIES):
            try:
                response = await litellm.acompletion(
                    model=settings_model,
                    messages=messages,
                    tools=SOURCING_TOOLS,
                    tool_choice="auto",
                    temperature=0.1,
                )
                break  # success — exit retry loop
            except (RateLimitError, ServiceUnavailableError) as e:
                if attempt < MAX_RETRIES - 1:
                    wait = 20 * (attempt + 1)  # 20s, 40s, 60s
                    logger.warning(
                        "Sourcing LLM unavailable — retrying",
                        extra={
                            "attempt": attempt + 1,
                            "max_retries": MAX_RETRIES,
                            "wait_seconds": wait,
                            "error": str(e)[:100],
                        }
                    )
                    import asyncio as _asyncio
                    await _asyncio.sleep(wait)
                else:
                    logger.error(
                        "Sourcing LLM failed after all retries",
                        extra={"attempts": MAX_RETRIES, "error": str(e)[:200]}
                    )
                    raise

        if response is None:
            logger.error("Sourcing: no response after retries")
            return ""

        if not response.choices:
            logger.warning(
                "LLM returned empty choices list",
                extra={"model": settings_model},
            )
            return ""

        message = response.choices[0].message
        tool_calls = getattr(message, "tool_calls", None) or []
        content = getattr(message, "content", None) or ""

        finish_reason = getattr(response.choices[0], "finish_reason", "") or ""
        # Gemini uses 'STOP', Groq uses 'stop'
        is_done = finish_reason.upper() in ("STOP", "END", "LENGTH")
        has_tool_calls = bool(tool_calls)

        if not has_tool_calls and not content:
            logger.warning(
                "LLM returned no tool calls and no content",
                extra={
                    "finish_reason": finish_reason,
                    "model": settings_model,
                },
            )
            return ""

        if not has_tool_calls:
            return content

        messages.append(message.model_dump())
        for tool_call in tool_calls:
            tool_name = tool_call.function.name
            try:
                tool_args = json.loads(tool_call.function.arguments)
            except (json.JSONDecodeError, ValueError):
                tool_args = {}

            tool_result = await _execute_search_tool(tool_name, tool_args)

            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": tool_result,
                }
            )

        final_response = None
        for attempt in range(MAX_RETRIES):
            try:
                final_response = await litellm.acompletion(
                    model=settings_model, messages=messages, temperature=0.1
                )
                break
            except (RateLimitError, ServiceUnavailableError) as e:
                if attempt < MAX_RETRIES - 1:
                    wait = 20 * (attempt + 1)
                    logger.warning(
                        "Sourcing final LLM call retrying",
                        extra={"attempt": attempt + 1, "wait": wait}
                    )
                    import asyncio as _asyncio
                    await _asyncio.sleep(wait)
                else:
                    raise

        if not final_response.choices:
            logger.warning(
                "LLM returned empty choices list on final response",
                extra={"model": settings_model},
            )
            return ""

        final_message = final_response.choices[0].message
        return getattr(final_message, "content", None) or ""
    except IndexError as e:
        logger.error(
            "Index error in tool call loop — "
            "likely empty LLM response",
            extra={"error": str(e), "model": settings_model},
        )
        return ""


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


async def sourcing_node(state: AgentState) -> dict[str, Any]:
    """Execute the Sourcing Agent node in the LangGraph graph.

    Searches for real estate listings across specified Riyadh districts
    using the Brave Search MCP tools. Updates AgentState with raw
    listings and advances the pipeline phase.

    Args:
        state: Current AgentState containing pipeline metadata.

    Returns:
        Partial state update dict with raw_listings and current_phase.
    """
    logger.info(
        "Sourcing agent started",
        extra={"run_id": state.run_id, "current_phase": state.current_phase},
    )

    # Run parameters (POST /api/v1/runs) travel in graph state; /analyze may omit districts.
    districts = state.districts or ANALYZE_FALLBACK_DISTRICTS
    cap = state.max_listings_per_district

    if state.use_mock_data:
        raw_listings = cap_per_district(_load_mock_raw_listings(), cap, scope=districts)
        logger.info(
            "Mock data fast-path",
            extra={"run_id": state.run_id, "districts": districts, "cap": cap, "listing_count": len(raw_listings)},
        )
        return {
            "raw_listings": raw_listings,
            "current_phase": "sourcing_complete",
            "errors": [],
        }

    settings = get_settings()
    missing = settings.missing_for_live_runs()
    if missing:
        message = f"Live sourcing needs {', '.join(missing)}"
        logger.error("Sourcing agent cannot run live", extra={"run_id": state.run_id, "missing": missing})
        return {
            "current_phase": "sourcing_failed",
            "errors": [{"phase": "sourcing", "error": message, "run_id": state.run_id}],
        }
    try:
        messages = build_sourcing_prompt(districts, cap)
        content = await _run_tool_call_loop(messages, settings.litellm_model)
        raw_listings = cap_per_district(_parse_raw_listings(content), cap)
        logger.info(
            "Sourcing agent completed",
            extra={"run_id": state.run_id, "listing_count": len(raw_listings)},
        )
        return {"raw_listings": raw_listings, "current_phase": "sourcing_complete"}
    except IngestionError as exc:
        logger.error(
            "Sourcing agent failed with ingestion error",
            exc_info=True,
            extra={"run_id": state.run_id},
        )
        return {
            "current_phase": "sourcing_failed",
            "errors": [{"phase": "sourcing", "error": str(exc), "run_id": state.run_id}],
        }
    except Exception as exc:
        logger.error(
            "Sourcing agent failed unexpectedly",
            exc_info=True,
            extra={"run_id": state.run_id},
        )
        return {
            "current_phase": "sourcing_failed",
            "errors": [{"phase": "sourcing", "error": str(exc), "run_id": state.run_id}],
        }
