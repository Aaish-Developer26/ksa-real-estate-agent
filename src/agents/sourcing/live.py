"""Live sourcing: search-result snippets → RawListings, deterministically.

For each district, ``site:`` queries per portal and property type are sent
in order of expected yield until the district has ``cap`` usable listings
(single-listing URL + price + area + district in scope) or its query budget
is spent. No listing page is fetched and no LLM is called: every field
comes from the result's URL, title and snippet (see ``extraction``).
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from typing import Any
from urllib.parse import unquote, urlparse

from src.agents.sourcing.extraction import ExtractedFields, clean_text, extract_fields
from src.agents.sourcing.portals import SITE_DOMAINS, Portal, PortalUrl, classify
from src.agents.sourcing.report import (
    SearchQueryResult,
    SourcingDropReason,
    SourcingReport,
)
from src.core.districts import display_name
from src.core.logging_setup import get_logger
from src.core.state import RawListing

logger = get_logger(__name__)

SearchFn = Callable[[str, int], Awaitable[list[dict[str, str]]]]

RESULTS_PER_QUERY = 20  # Brave's maximum per request

# Highest-yield first (diagnostic: Bayut gave 21 of 36 single listings, 15 with price+area).
QUERY_PLAN: tuple[tuple[Portal, str], ...] = (
    ("bayut", "apartment"),
    ("bayut", "villa"),
    ("propertyfinder", "apartment"),
    ("propertyfinder", "villa"),
    ("aqar", "apartment"),
    ("aqar", "villa"),
    ("wasalt", "apartment"),
    ("wasalt", "villa"),
)


def plan_queries(district: str, budget: int) -> list[str]:
    """Search queries for one district, highest expected yield first.

    Args:
        district: Canonical district id ("Al_Malqa"); queries use its display name.
        budget: Maximum number of queries.

    Returns:
        Up to ``budget`` queries, e.g. 'site:bayut.sa "Al Malqa" Riyadh apartment for sale'.
    """
    name = display_name(district)
    return [
        f'site:{SITE_DOMAINS[portal]} "{name}" Riyadh {property_type} for sale'
        for portal, property_type in QUERY_PLAN[: max(0, budget)]
    ]


def _usability(url: PortalUrl, fields: ExtractedFields, scope: list[str]) -> SourcingDropReason | None:
    """Why a single-listing result cannot be used, or None if it can."""
    if fields.price_sar is None:
        return "missing_price"
    if fields.area_sqm is None:
        return "sqft_suspect" if fields.area_issue == "sqft_suspect" else "missing_area"
    if fields.place_issue == "not_riyadh":
        return "not_riyadh"
    if fields.district is None:
        return "unknown_district"
    if fields.district not in scope:
        return "out_of_scope"
    return None


def build_raw_listing(hit: dict[str, str], url: PortalUrl, fields: ExtractedFields) -> RawListing:
    """RawListing built in code from a classified, extracted search result.

    Args:
        hit: Search result (url, title, snippet).
        url: Its URL classification.
        fields: Extracted price/area/district/type (all present).

    Returns:
        The raw listing, with canonical price/area strings and their sources.
    """
    price, area = fields.price_sar or 0.0, fields.area_sqm or 0.0
    return RawListing(
        listing_id=url.listing_id,
        source_url=hit.get("url"),
        raw_title=clean_text(hit.get("title")),
        raw_price=f"{price:.0f} SAR",
        raw_area=f"{area:g} m²",
        raw_location=display_name(fields.district or ""),
        raw_property_type=fields.property_type,
        raw_description=clean_text(hit.get("snippet")),
        scraped_at=datetime.now(timezone.utc).isoformat(),
        portal=url.portal,
        price_source=fields.price_source,
        area_source=fields.area_source,
        area_issue=fields.area_issue,
        ad_licence_number=fields.ad_licence_number,
    )


class _Collector:
    """Dedupe, per-district caps and report counts across a run's queries."""

    def __init__(self, scope: list[str], cap: int, report: SourcingReport) -> None:
        self.scope, self.cap, self.report = scope, cap, report
        self.seen: set[str] = set()
        self.kept: list[RawListing] = []
        self.per_district: dict[str, int] = {}

    def usable_in(self, district: str) -> int:
        return self.per_district.get(district, 0)

    def add_hit(self, hit: dict[str, str], query: SearchQueryResult) -> None:
        """Classify, extract and keep (or drop with a reason) one search result."""
        url = classify(hit.get("url"))
        stats = self.report.portal(url.portal)
        stats.results += 1
        if not url.is_single_listing or url.listing_id is None:
            self.report.drop("not_single_listing")
            return
        if url.listing_id in self.seen:
            self.report.drop("duplicate")
            return
        self.seen.add(url.listing_id)
        query.single_listings += 1
        path = classify_path(hit.get("url"))
        fields = extract_fields(url.portal, hit.get("title"), hit.get("snippet"), path)
        stats.single_listings += 1
        stats.with_price += fields.price_sar is not None
        stats.with_area += fields.area_sqm is not None
        stats.with_both += fields.price_sar is not None and fields.area_sqm is not None
        reason = _usability(url, fields, self.scope)
        if reason is None and self.usable_in(fields.district or "") >= self.cap:
            reason = "over_cap"
        if reason is not None:
            self.report.drop(reason)
            return
        district = fields.district or ""
        self.per_district[district] = self.usable_in(district) + 1
        self.kept.append(build_raw_listing(hit, url, fields))
        stats.kept += 1
        query.kept += 1


def classify_path(url: str | None) -> str:
    """Decoded URL path (used for district/type keywords).

    Args:
        url: Result URL.

    Returns:
        The path, percent-decoded ("" for a missing URL).
    """
    return unquote(urlparse(url or "").path)


async def _run_query(search: SearchFn, district: str, query: str, report: SourcingReport) -> tuple[SearchQueryResult, list[dict[str, str]]]:
    """Send one query, recording its result count or error in the report."""
    entry = SearchQueryResult(district=district, query=query)
    report.queries.append(entry)
    try:
        hits = await search(query, RESULTS_PER_QUERY)
    except Exception as exc:
        entry.error = f"{type(exc).__name__}: {exc}"
        logger.error("Live search failed", exc_info=True, extra={"query": query})
        return entry, []
    entry.results = len(hits)
    return entry, hits


async def search_listings(
    districts: list[str],
    cap: int,
    budget_per_district: int,
    search: SearchFn,
    report: SourcingReport,
) -> list[RawListing]:
    """Over-fetch per district until ``cap`` usable listings or the budget is spent.

    Args:
        districts: Canonical districts of the run (also the scope).
        cap: Usable listings wanted per district.
        budget_per_district: Maximum queries per district.
        search: Search function ``(query, count) -> results``.
        report: Sourcing report to fill in.

    Returns:
        Kept raw listings, at most ``cap`` per district, deduplicated by
        (portal, listing id).
    """
    collector = _Collector(districts, cap, report)
    report.query_budget = budget_per_district * len(districts)
    for district in districts:
        for query in plan_queries(district, budget_per_district):
            if collector.usable_in(district) >= cap:
                break
            entry, hits = await _run_query(search, district, query, report)
            for hit in hits:
                collector.add_hit(hit, entry)
            logger.info(
                "Live search: %s -> %d results, %d single listings, %d kept",
                query, entry.results, entry.single_listings, entry.kept,
                extra={"district": district, "error": entry.error},
            )
    return collector.kept


def summarise(report: SourcingReport) -> dict[str, Any]:
    """Short per-portal summary for logs.

    Args:
        report: The sourcing report.

    Returns:
        portal → (results, single, both, kept).
    """
    return {name: (s.results, s.single_listings, s.with_both, s.kept) for name, s in report.portals.items()}
