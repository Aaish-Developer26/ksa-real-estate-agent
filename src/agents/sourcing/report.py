"""What one sourcing run did: searches, per-portal yield, drops and why it ended as it did.

Pure data and rules (no I/O). The report travels in graph state as a plain
dict (``AgentState.sourcing_report``) and in the sourcing run event payload.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

SourcingOutcome = Literal["ok", "no_results", "no_usable_listings", "failed"]

SourcingDropReason = Literal[
    "not_single_listing",
    "missing_price",
    "missing_area",
    "sqft_suspect",
    "not_riyadh",
    "unknown_district",
    "out_of_scope",
    "duplicate",
    "over_cap",
]

# Display / payload order.
SOURCING_DROP_REASONS: tuple[SourcingDropReason, ...] = (
    "not_single_listing",
    "missing_price",
    "missing_area",
    "sqft_suspect",
    "not_riyadh",
    "unknown_district",
    "out_of_scope",
    "duplicate",
    "over_cap",
)

REASON_NO_RESULTS = "search returned 0 results"


class SearchQueryResult(BaseModel):
    """One search query.

    Attributes:
        district: Canonical district the query was for.
        query: Query string sent to the search API.
        results: Results returned (0 when the call failed).
        single_listings: Results whose URL is a single listing.
        kept: Listings kept from this query.
        error: Error message when the call raised, else None.
    """

    district: str
    query: str
    results: int = 0
    single_listings: int = 0
    kept: int = 0
    error: str | None = None


class PortalStats(BaseModel):
    """Yield of one portal across the run's searches.

    Attributes:
        results: Search results from this portal.
        single_listings: …whose URL is a single listing (duplicates excluded).
        with_price: …single listings with a price in the title/snippet.
        with_area: …with an area in m².
        with_both: …with both.
        kept: Listings kept (also in scope and under the cap).
    """

    results: int = 0
    single_listings: int = 0
    with_price: int = 0
    with_area: int = 0
    with_both: int = 0
    kept: int = 0


class SourcingReport(BaseModel):
    """Collects what a sourcing run did; finalised by ``finish``.

    Attributes:
        mode: "live" (search API) or "demo" (mock dataset).
        query_budget: Maximum queries for the run (per-district budget × districts).
        queries: Every query sent, in order.
        portals: Yield per portal ("bayut", "aqar", …, "other").
        dropped: Results not kept, by reason.
        items_parsed: Demo only — listings in the mock dataset.
        items_kept: Listings handed to cleaning.
        llm_calls: LLM calls made by sourcing (0: extraction is deterministic).
        outcome: How sourcing ended.
        reason: Plain-language reason for an empty or failed result.
    """

    mode: Literal["live", "demo"] = "live"
    query_budget: int = 0
    queries: list[SearchQueryResult] = Field(default_factory=list)
    portals: dict[str, PortalStats] = Field(default_factory=dict)
    dropped: dict[str, int] = Field(default_factory=dict)
    items_parsed: int = 0
    items_kept: int = 0
    llm_calls: int = 0
    outcome: SourcingOutcome = "ok"
    reason: str | None = None

    @property
    def search_errors(self) -> int:
        """Number of queries that raised."""
        return sum(1 for query in self.queries if query.error)

    @property
    def first_error(self) -> str | None:
        """Message of the first failed query, if any."""
        return next((query.error for query in self.queries if query.error), None)

    @property
    def results_total(self) -> int:
        """Search results across all queries."""
        return sum(query.results for query in self.queries)

    @property
    def all_searches_failed(self) -> bool:
        """True when at least one query ran and every one of them failed."""
        return bool(self.queries) and self.search_errors == len(self.queries)

    def portal(self, name: str) -> PortalStats:
        """Stats for a portal, created on first use.

        Args:
            name: Portal name.

        Returns:
            The portal's stats (mutable).
        """
        return self.portals.setdefault(name, PortalStats())

    def drop(self, reason: SourcingDropReason) -> None:
        """Count one dropped result.

        Args:
            reason: Why it was not kept.
        """
        self.dropped[reason] = self.dropped.get(reason, 0) + 1

    def fail(self, reason: str) -> SourcingReport:
        """Mark sourcing failed.

        Args:
            reason: Plain-language failure reason.

        Returns:
            This report.
        """
        self.outcome, self.reason = "failed", reason
        return self

    def _top_drops(self) -> str:
        top = sorted(((count, reason) for reason, count in self.dropped.items() if count), reverse=True)[:3]
        return ", ".join(f"{reason} {count}" for count, reason in top)

    def finish(self, items_kept: int) -> SourcingReport:
        """Record the kept count and derive the outcome of a non-failed run.

        Args:
            items_kept: Listings handed to cleaning.

        Returns:
            This report.
        """
        self.items_kept = items_kept
        if self.outcome == "failed" or items_kept > 0:
            return self
        if self.results_total == 0:
            self.outcome, self.reason = "no_results", REASON_NO_RESULTS
        else:
            self.outcome = "no_usable_listings"
            self.reason = (
                f"searches returned {self.results_total} results, but none was a single listing "
                f"with price, area and a selected district ({self._top_drops()})"
            )
        if self.search_errors:
            self.reason += f" ({self.search_errors} of {len(self.queries)} searches failed: {self.first_error})"
        return self

    def to_payload(self) -> dict[str, Any]:
        """JSON-serialisable form for graph state and run events.

        Returns:
            The report fields plus derived counts; ``dropped`` lists every
            reason (0 when none).
        """
        return {
            **self.model_dump(),
            "dropped": {reason: self.dropped.get(reason, 0) for reason in SOURCING_DROP_REASONS},
            "queries_used": len(self.queries),
            "search_errors": self.search_errors,
            "first_error": self.first_error,
            "results_total": self.results_total,
        }
