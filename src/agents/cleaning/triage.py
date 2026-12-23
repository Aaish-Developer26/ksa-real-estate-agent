"""Listing triage for the Cleaning Agent: why a sourced listing is not usable.

Pure deterministic Python, no I/O, no LLM. The cleaning node counts every
dropped listing by reason so each run reports an honest data funnel.
"""

from __future__ import annotations

from collections import Counter
from typing import Any, Literal
from urllib.parse import urlparse

DropReason = Literal[
    "non_listing_url",
    "missing_price",
    "missing_area",
    "unknown_district",
    "out_of_scope",
    "failed_validation",
]

# Display / payload order.
DROP_REASONS: tuple[DropReason, ...] = (
    "non_listing_url",
    "missing_price",
    "missing_area",
    "unknown_district",
    "out_of_scope",
    "failed_validation",
)

_NON_LISTING_SEGMENTS = frozenset({
    "search", "results", "news", "blog", "blogs", "article", "articles", "category",
    "categories", "tag", "tags", "help", "about", "contact", "login", "signup", "guides",
})
_SEARCH_QUERY_KEYS = ("q=", "query=", "search=", "keyword=")


def is_listing_url(url: str | None) -> bool:
    """Heuristic: does the URL point at a single listing page?

    Home pages, search/news/blog pages and URLs without an id-like path
    segment (one containing a digit) are not listings. A missing URL is
    not evidence either way and is accepted.

    Args:
        url: Source URL of the listing.

    Returns:
        True if the URL plausibly identifies one listing.
    """
    if not url:
        return True
    parsed = urlparse(url.strip())
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return False
    segments = [segment.lower() for segment in parsed.path.split("/") if segment]
    if not segments or any(segment in _NON_LISTING_SEGMENTS for segment in segments):
        return False
    if any(key in parsed.query.lower() for key in _SEARCH_QUERY_KEYS):
        return False
    return any(any(char.isdigit() for char in segment) for segment in segments)


def precheck(entry: dict[str, Any]) -> DropReason | None:
    """Checks that need no LLM: URL, price and area.

    Args:
        entry: Deterministic cleaning entry (source_url, price_sar, area_sqm).

    Returns:
        The first failing reason, or None if the listing may continue.
    """
    if not is_listing_url(entry.get("source_url")):
        return "non_listing_url"
    if not entry.get("price_sar") or entry["price_sar"] <= 0:
        return "missing_price"
    if not entry.get("area_sqm") or entry["area_sqm"] <= 0:
        return "missing_area"
    return None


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


def build_funnel(found: int, valid: int, drops: Counter[str]) -> dict[str, Any]:
    """Assemble the run's data funnel.

    Args:
        found: Listings sourced.
        valid: Listings that passed cleaning.
        drops: Dropped listings counted by reason.

    Returns:
        ``{"found", "valid", "dropped", "dropped_by_reason"}`` with every
        reason present (zero when unused), in display order.
    """
    return {
        "found": found,
        "valid": valid,
        "dropped": sum(drops.values()),
        "dropped_by_reason": {reason: drops.get(reason, 0) for reason in DROP_REASONS},
    }
