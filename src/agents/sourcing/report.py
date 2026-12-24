"""What one sourcing run did: searches, results, errors and why it ended as it did.

Pure data and rules (no I/O). The report travels in graph state as a plain
dict (``AgentState.sourcing_report``) and in the sourcing run event payload.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

SourcingOutcome = Literal["ok", "no_results", "no_listings_extracted", "failed"]

REASON_NO_RESULTS = "search returned 0 results"


class SearchQueryResult(BaseModel):
    """One search tool call.

    Attributes:
        tool: Tool name the model called.
        query: Query string sent to the search API.
        results: Number of results returned (0 when the call failed).
        error: Error message when the call raised, else None.
    """

    tool: str
    query: str
    results: int = 0
    error: str | None = None


class SourcingReport(BaseModel):
    """Collects what a sourcing run did; finalised by ``finish``.

    Attributes:
        mode: "live" (search + LLM) or "demo" (mock dataset).
        queries: Every search tool call, in order.
        tool_calls: Number of tool calls the model made.
        tool_skips: Times the model answered without calling a tool.
        items_parsed: Listings parsed from the model's final answer.
        items_kept: Listings kept after the per-district cap.
        outcome: How sourcing ended.
        reason: Plain-language reason for an empty or failed result.
    """

    mode: Literal["live", "demo"] = "live"
    queries: list[SearchQueryResult] = Field(default_factory=list)
    tool_calls: int = 0
    tool_skips: int = 0
    items_parsed: int = 0
    items_kept: int = 0
    outcome: SourcingOutcome = "ok"
    reason: str | None = None

    @property
    def search_errors(self) -> int:
        """Number of search calls that raised."""
        return sum(1 for query in self.queries if query.error)

    @property
    def first_error(self) -> str | None:
        """Message of the first failed search call, if any."""
        return next((query.error for query in self.queries if query.error), None)

    @property
    def results_total(self) -> int:
        """Search results across all calls."""
        return sum(query.results for query in self.queries)

    @property
    def all_searches_failed(self) -> bool:
        """True when at least one search ran and every one of them failed."""
        return bool(self.queries) and self.search_errors == len(self.queries)

    def record_search(self, tool: str, query: str, results: int, error: str | None = None) -> None:
        """Append one search tool call.

        Args:
            tool: Tool name.
            query: Query sent.
            results: Results returned.
            error: Error message if the call raised.
        """
        self.queries.append(SearchQueryResult(tool=tool, query=query, results=results, error=error))

    def fail(self, reason: str) -> SourcingReport:
        """Mark sourcing failed.

        Args:
            reason: Plain-language failure reason.

        Returns:
            This report.
        """
        self.outcome, self.reason = "failed", reason
        return self

    def finish(self, items_parsed: int, items_kept: int) -> SourcingReport:
        """Record the parse/cap counts and derive the outcome of a non-failed run.

        Args:
            items_parsed: Listings parsed from the model's answer.
            items_kept: Listings kept after the cap.

        Returns:
            This report.
        """
        self.items_parsed, self.items_kept = items_parsed, items_kept
        if self.outcome == "failed" or items_kept > 0:
            return self
        if self.results_total == 0:
            self.outcome, self.reason = "no_results", REASON_NO_RESULTS
        else:
            self.outcome = "no_listings_extracted"
            self.reason = f"the model extracted 0 listings from {self.results_total} search results"
        if self.search_errors:
            self.reason += f" ({self.search_errors} of {len(self.queries)} searches failed: {self.first_error})"
        return self

    def to_payload(self) -> dict[str, Any]:
        """JSON-serialisable form for graph state and run events.

        Returns:
            The report fields plus the derived error counts.
        """
        return {
            **self.model_dump(),
            "answered_without_tools": self.tool_skips > 0,
            "search_errors": self.search_errors,
            "first_error": self.first_error,
            "results_total": self.results_total,
        }
