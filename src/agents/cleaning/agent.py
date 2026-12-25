"""Implements the Cleaning Agent responsible for listing normalization.

Uses a two-pass approach: deterministic numeric normalization
(normalizer.py) followed by LLM-based semantic enrichment (prompts.py).
Listings that cannot be used are dropped with a reason (triage.py) and
counted in the run's data funnel; checks that need no LLM run first, so
dropped listings never cost LLM credits.
"""

from __future__ import annotations

import asyncio
import json
from collections import Counter
from datetime import datetime, timezone
from typing import Any

from pydantic import ValidationError

from src.agents.cleaning.normalizer import (
    compute_price_per_sqm,
    extract_rera_number,
    normalize_district,
    normalize_property_type,
    parse_area_sqm,
    parse_price_sar,
)
from src.agents.cleaning.outliers import mark_price_outliers
from src.agents.cleaning.prompts import build_cleaning_prompt
from src.agents.cleaning.triage import SanityLimits, build_funnel, precheck, scope_check
from src.core import llm
from src.core.config import Settings, get_settings
from src.core.districts import ANALYZE_FALLBACK_DISTRICTS, canonical_district
from src.core.logging_setup import get_logger
from src.core.state import AgentState, CleanedListing, RawListing

logger = get_logger(__name__)

_FOREIGN_OWNERSHIP_APPROVED_ZONES = {"KAFD", "Diplomatic_Quarter", "DQ"}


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


def _deterministic_pass(raw_listings: list[RawListing]) -> list[dict[str, Any]]:
    """Apply deterministic numeric/textual normalization to raw listings.

    Args:
        raw_listings: Raw listings sourced by the Sourcing Agent.

    Returns:
        List of partially-cleaned dicts with deterministic fields filled in.
    """
    results: list[dict[str, Any]] = []
    for idx, raw_listing in enumerate(raw_listings):
        listing_dict = raw_listing.model_dump()
        price_sar = parse_price_sar(listing_dict.get("raw_price"))
        area_sqm = parse_area_sqm(listing_dict.get("raw_area"))

        # Level 1: Try regex extraction from rera_number field
        raw_rera = listing_dict.get("rera_number")
        rera = extract_rera_number(raw_rera) if raw_rera else None

        # Level 2: If not found, try extracting from description
        if not rera:
            rera = extract_rera_number(
                listing_dict.get("raw_description") or ""
            )

        # Level 3: If raw_rera exists and looks like a number,
        # use it directly even if regex didn't match perfectly
        if not rera and raw_rera:
            cleaned_raw = str(raw_rera).strip()
            if cleaned_raw and cleaned_raw.lower() not in (
                "none", "null", "", "n/a"
            ):
                rera = cleaned_raw

        results.append(
            {
                "listing_id": listing_dict.get("listing_id") or f"unknown-{idx}",
                "source_url": listing_dict.get("source_url") or "",
                "raw_title": listing_dict.get("raw_title"),
                "price_sar": price_sar,
                "area_sqm": area_sqm,
                "price_per_sqm": compute_price_per_sqm(price_sar, area_sqm),
                "district": normalize_district(listing_dict.get("raw_location")),
                "property_type": normalize_property_type(
                    listing_dict.get("raw_property_type")
                ),
                "rera_number": rera,
                "is_waqf": listing_dict.get("is_waqf", False),
                "portal": listing_dict.get("portal"),
                "price_source": listing_dict.get("price_source"),
                "area_source": listing_dict.get("area_source"),
            }
        )
    return results


async def _semantic_pass(
    raw_listings: list[RawListing], model: str
) -> dict[str, dict[str, Any]]:
    """Run the LLM semantic enrichment pass over raw listings.

    Batched to respect Groq free-tier TPM rate limits: at most
    BATCH_SIZE listings are sent per LLM call, with a pause between
    batches.

    Args:
        raw_listings: Raw listings to translate and semantically enrich.
        model: The LiteLLM model identifier to use.

    Returns:
        A lookup dict mapping listing_id to its semantic enrichment dict.
        Batches that fail are logged and skipped — cleaning proceeds
        with deterministic results only for those listings (graceful
        degradation).
    """
    BATCH_SIZE = 10  # noqa: N806
    BATCH_SLEEP_SECONDS = 10  # noqa: N806
    semantic_lookup: dict[str, dict[str, Any]] = {}

    raw_dicts_for_llm = [rl.model_dump() for rl in raw_listings]

    for batch_start in range(0, len(raw_dicts_for_llm), BATCH_SIZE):
        batch = raw_dicts_for_llm[batch_start : batch_start + BATCH_SIZE]
        batch_num = batch_start // BATCH_SIZE + 1
        total_batches = (len(raw_dicts_for_llm) + BATCH_SIZE - 1) // BATCH_SIZE

        logger.info(
            "Processing cleaning batch",
            extra={
                "batch": batch_num,
                "total_batches": total_batches,
                "batch_size": len(batch),
            },
        )

        try:
            messages = build_cleaning_prompt(batch)
            response = await llm.acompletion(
                model=model, messages=messages, temperature=0.1
            )
            content = response.choices[0].message.content or ""
            parsed = json.loads(_strip_code_fences(content))
            items = parsed.get("cleaned_items", [])
            for item in items:
                listing_id = item.get("listing_id")
                if listing_id:
                    semantic_lookup[listing_id] = item
        except Exception as exc:
            logger.error(
                "Cleaning batch LLM failed — using deterministic only",
                exc_info=True,
                extra={"batch": batch_num, "error": str(exc)},
            )

        if batch_start + BATCH_SIZE < len(raw_dicts_for_llm):
            logger.info(
                "Rate limit pause between batches",
                extra={"sleep_seconds": BATCH_SLEEP_SECONDS},
            )
            await asyncio.sleep(BATCH_SLEEP_SECONDS)

    return semantic_lookup


def _merge_entry(
    entry: dict[str, Any], semantic: dict[str, Any], district: str, normalized_at: str
) -> dict[str, Any]:
    """Merge a deterministic entry with its semantic enrichment result.

    Args:
        entry: Deterministic fields for one listing.
        semantic: Semantic enrichment dict for the same listing (may be empty).
        district: Canonical district already resolved for the listing.
        normalized_at: ISO timestamp to stamp on the merged listing.

    Returns:
        A dict matching the CleanedListing schema, ready for validation.
    """
    property_type = entry["property_type"]
    if property_type == "other":
        property_type = semantic.get("inferred_property_type", "other")
    return {
        "listing_id": entry["listing_id"],
        "source_url": entry["source_url"],
        "title_en": semantic.get("title_en") or entry.get("raw_title") or "",
        "price_sar": entry["price_sar"],
        "area_sqm": entry["area_sqm"],
        "price_per_sqm": entry["price_per_sqm"],
        "district": district,
        "property_type": property_type,
        "rera_number": entry["rera_number"],
        "is_waqf": entry["is_waqf"],
        "is_foreign_ownership_restricted": district not in _FOREIGN_OWNERSHIP_APPROVED_ZONES,
        "normalized_at": normalized_at,
        "portal": entry.get("portal"),
        "price_source": entry.get("price_source"),
        "area_source": entry.get("area_source"),
    }


def _finalize(
    survivors: list[dict[str, Any]],
    semantic_lookup: dict[str, dict[str, Any]],
    scope: list[str],
    drops: Counter[str],
) -> list[CleanedListing]:
    """Resolve districts, apply the run's scope and validate each survivor.

    Args:
        survivors: Entries that passed the pre-LLM checks.
        semantic_lookup: Semantic enrichment keyed by listing_id.
        scope: The run's canonical districts.
        drops: Drop counter, updated in place with any new drops.

    Returns:
        Validated cleaned listings.
    """
    cleaned: list[CleanedListing] = []
    normalized_at = datetime.now(timezone.utc).isoformat()
    for entry in survivors:
        semantic = semantic_lookup.get(entry["listing_id"], {})
        district = entry["district"] or canonical_district(semantic.get("inferred_district"))
        reason = scope_check(district, scope)
        if reason is not None or district is None:
            drops[reason or "unknown_district"] += 1
            continue
        try:
            cleaned.append(CleanedListing(**_merge_entry(entry, semantic, district, normalized_at)))
        except ValidationError as exc:
            drops["failed_validation"] += 1
            logger.warning(
                "Dropping listing that failed CleanedListing validation",
                extra={"listing_id": entry["listing_id"], "error": str(exc)},
            )
    return cleaned


def sanity_limits(settings: Settings) -> SanityLimits:
    """Plausibility ranges from settings.

    Args:
        settings: Application settings.

    Returns:
        The configured ``SanityLimits``.
    """
    return SanityLimits(
        min_area_sqm=settings.min_area_sqm,
        max_area_sqm=settings.max_area_sqm,
        min_price_per_sqm=settings.min_price_per_sqm,
        max_price_per_sqm=settings.max_price_per_sqm,
    )


def _triage(
    raw_listings: list[RawListing], limits: SanityLimits
) -> tuple[list[dict[str, Any]], list[RawListing], Counter[str]]:
    """Deterministic pass plus the checks that need no LLM.

    Args:
        raw_listings: Sourced listings.
        limits: Plausibility ranges.

    Returns:
        (surviving entries, their raw listings, drops counted by reason).
    """
    drops: Counter[str] = Counter()
    survivors: list[dict[str, Any]] = []
    survivor_raws: list[RawListing] = []
    for raw, entry in zip(raw_listings, _deterministic_pass(raw_listings)):
        reason = precheck(entry, limits)
        if reason is None:
            survivors.append(entry)
            survivor_raws.append(raw)
        else:
            drops[reason] += 1
    return survivors, survivor_raws, drops


async def cleaning_node(state: AgentState) -> dict[str, Any]:
    """Execute the Cleaning Agent node.

    Deterministic normalization and pre-LLM triage (URL, price, area,
    plausibility), LLM semantic enrichment for the survivors only, then
    district / scope resolution, schema validation and price/m² outlier
    flags. Every drop is counted by reason in ``data_funnel``; outliers
    are kept and counted as ``flagged_outliers``.

    Args:
        state: Current AgentState with raw_listings populated.

    Returns:
        Partial state update with cleaned_listings, data_funnel and
        current_phase.
    """
    found = len(state.raw_listings)
    if not found:
        logger.warning("No raw listings to clean", extra={"run_id": state.run_id})
        return {
            "current_phase": "cleaning_skipped",
            "cleaned_listings": [],
            "data_funnel": build_funnel(0, 0, Counter()),
        }

    settings = get_settings()
    scope = state.districts or ANALYZE_FALLBACK_DISTRICTS
    survivors, survivor_raws, drops = _triage(state.raw_listings, sanity_limits(settings))

    # No survivors → no LLM call, no credits spent.
    semantic_lookup = (
        await _semantic_pass(survivor_raws, settings.litellm_model) if survivors else {}
    )
    cleaned_listings = mark_price_outliers(
        _finalize(survivors, semantic_lookup, scope, drops),
        settings.outlier_min_district_listings,
        settings.outlier_robust_z,
    )
    flagged = sum(listing.is_price_outlier for listing in cleaned_listings)
    funnel = build_funnel(found, len(cleaned_listings), drops, flagged)

    logger.info("Cleaning complete", extra={"run_id": state.run_id, "funnel": funnel})
    return {
        "cleaned_listings": cleaned_listings,
        "data_funnel": funnel,
        "current_phase": "cleaning_complete",
    }
