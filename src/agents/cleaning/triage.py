"""Listing triage for the Cleaning Agent: why a sourced listing is not usable.

Pure deterministic Python, no I/O, no LLM. The cleaning node counts every
dropped listing by reason so each run reports an honest data funnel.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Any, Literal

from src.agents.sourcing.portals import classify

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

# Display / payload order.
DROP_REASONS: tuple[DropReason, ...] = (
    "non_listing_url",
    "missing_price",
    "missing_area",
    "implausible_area",
    "implausible_price_per_sqm",
    "unknown_district",
    "out_of_scope",
    "failed_validation",
)


@dataclass(frozen=True)
class SanityLimits:
    """Inclusive plausibility ranges for a listing (see Settings for defaults).

    Attributes:
        min_area_sqm: Smallest plausible area, m².
        max_area_sqm: Largest plausible area, m².
        min_price_per_sqm: Lowest plausible price per m², SAR.
        max_price_per_sqm: Highest plausible price per m², SAR.
    """

    min_area_sqm: float = 20.0
    max_area_sqm: float = 50_000.0
    min_price_per_sqm: float = 500.0
    max_price_per_sqm: float = 60_000.0


def is_listing_url(url: str | None) -> bool:
    """Does the URL point at a single listing page?

    Uses the per-portal classifier (Bayut, Aqar, Property Finder, Wasalt
    patterns; a conservative generic rule for other hosts), so portal
    index, pagination and filter pages are rejected. A missing URL is not
    evidence either way and is accepted.

    Args:
        url: Source URL of the listing.

    Returns:
        True if the URL identifies one listing.
    """
    if not url:
        return True
    return classify(url).is_single_listing


def plausibility_check(
    area_sqm: float, price_per_sqm: float, limits: SanityLimits
) -> DropReason | None:
    """Hard sanity rules: values no real Riyadh listing can have.

    Bounds are inclusive: a value equal to a limit passes.

    Args:
        area_sqm: Listing area, m² (> 0).
        price_per_sqm: Listing price per m², SAR (> 0).
        limits: The plausibility ranges.

    Returns:
        "implausible_area", "implausible_price_per_sqm", or None.
    """
    if not limits.min_area_sqm <= area_sqm <= limits.max_area_sqm:
        return "implausible_area"
    if not limits.min_price_per_sqm <= price_per_sqm <= limits.max_price_per_sqm:
        return "implausible_price_per_sqm"
    return None


def precheck(entry: dict[str, Any], limits: SanityLimits | None = None) -> DropReason | None:
    """Checks that need no LLM: URL, price, area and plausibility.

    Args:
        entry: Deterministic cleaning entry (source_url, price_sar, area_sqm).
        limits: Plausibility ranges (defaults to ``SanityLimits()``).

    Returns:
        The first failing reason, or None if the listing may continue.
    """
    if not is_listing_url(entry.get("source_url")):
        return "non_listing_url"
    if not entry.get("price_sar") or entry["price_sar"] <= 0:
        return "missing_price"
    if not entry.get("area_sqm") or entry["area_sqm"] <= 0:
        return "missing_area"
    return plausibility_check(
        float(entry["area_sqm"]), entry["price_sar"] / entry["area_sqm"], limits or SanityLimits()
    )


def scope_check(district: str | None, scope: list[str]) -> DropReason | None:
    """District checks, after the LLM may have inferred a district.

    Args:
        district: Canonical district, or None if it could not be mapped.
        scope: The run's selected canonical districts.

    Returns:
        "unknown_district", "out_of_scope", or None if in scope.
    """
    if district is None:
        return "unknown_district"
    if scope and district not in scope:
        return "out_of_scope"
    return None


def build_funnel(
    found: int, valid: int, drops: Counter[str], flagged_outliers: int = 0
) -> dict[str, Any]:
    """Assemble the run's data funnel.

    Args:
        found: Listings sourced.
        valid: Listings that passed cleaning.
        drops: Dropped listings counted by reason.
        flagged_outliers: Valid listings flagged as price/m² outliers (kept).

    Returns:
        ``{"found", "valid", "dropped", "dropped_by_reason",
        "flagged_outliers"}`` with every reason present (zero when unused),
        in display order.
    """
    return {
        "found": found,
        "valid": valid,
        "dropped": sum(drops.values()),
        "dropped_by_reason": {reason: drops.get(reason, 0) for reason in DROP_REASONS},
        "flagged_outliers": flagged_outliers,
    }
