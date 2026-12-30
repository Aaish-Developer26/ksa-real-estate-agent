"""Plain-text investment report assembly (pure functions, no LLM, no I/O)."""

from __future__ import annotations

from collections import Counter
from typing import Any

from src.agents.sourcing.portals import display_listing_id, portal_label
from src.core.districts import display_name
from src.core.state import AgentState, CleanedListing
from src.tools.quant_tools import compute_undervalue_discount

RULE = "═══════════════════════════════════════════════════"

DROP_REASON_LABELS: dict[str, str] = {
    "non_listing_url": "non-listing URL",
    "missing_price": "missing price",
    "missing_area": "missing area",
    "implausible_area": "implausible area",
    "implausible_price_per_sqm": "implausible price/m²",
    "unknown_district": "unknown district",
    "out_of_scope": "outside selected districts",
    "failed_validation": "failed validation",
}


def _district_label(district: str) -> str:
    """"Al_Malqa" → "Al Malqa" (the district's display name)."""
    return display_name(district)


def split_benchmarks(
    benchmarks: dict[str, float], districts: list[str]
) -> tuple[dict[str, float], list[str]]:
    """Separate usable benchmarks from districts without usable data.

    Args:
        benchmarks: District → benchmark SAR/m² from the analyst.
        districts: The run's selected districts.

    Returns:
        (benchmarks > 0 sorted by district, districts with no or zero
        benchmark sorted by name).
    """
    usable = {d: v for d, v in sorted(benchmarks.items()) if v and v > 0}
    insufficient = sorted((set(districts) | set(benchmarks)) - set(usable))
    return usable, insufficient


def funnel_line(funnel: dict[str, Any]) -> str:
    """One-line data funnel, e.g. "Found 20 → valid 16 (dropped 4: missing area 4)".

    Args:
        funnel: The run's data funnel.

    Returns:
        Human-readable summary ("" when no funnel was recorded).
    """
    if not funnel:
        return ""
    reasons = [
        f"{DROP_REASON_LABELS.get(reason, reason)} {count}"
        for reason, count in funnel.get("dropped_by_reason", {}).items()
        if count
    ]
    dropped = funnel.get("dropped", 0)
    detail = f" (dropped {dropped}: {', '.join(reasons)})" if reasons else f" (dropped {dropped})"
    flagged = funnel.get("flagged_outliers", 0)
    suspects = f"; {flagged} flagged as price outliers (kept)" if flagged else ""
    return f"Found {funnel.get('found', 0)} → valid {funnel.get('valid', 0)}{detail}{suspects}"


def source_label(listing: CleanedListing) -> str:
    """Where a listing's figures came from, e.g. "Bayut snippet (price: title, area: snippet)".

    Args:
        listing: A cleaned listing.

    Returns:
        The provenance label ("demo dataset" for mock data).
    """
    if listing.portal is None:
        return "demo dataset"
    return f"{portal_label(listing.portal)} search result (price: {listing.price_source or '?'}, area: {listing.area_source or '?'})"


def data_source_lines(state: AgentState) -> list[str]:
    """DATA SOURCE section: portals used and where the figures came from.

    Args:
        state: State after cleaning.

    Returns:
        Report lines.
    """
    live = [listing for listing in state.cleaned_listings if listing.portal is not None]
    if not live:
        return ["  Demo dataset (mock listings) — not live market data."]
    portals = Counter(portal_label(item.portal or '') for item in live)
    prices: Counter[str] = Counter(str(item.price_source or "unknown") for item in live)
    areas: Counter[str] = Counter(str(item.area_source or "unknown") for item in live)

    def _fmt(counter: Counter[str]) -> str:
        return ", ".join(f"{name} {count}" for name, count in counter.most_common())

    return [
        f"  Portals: {_fmt(portals)}",
        f"  Price taken from: {_fmt(prices)} · area taken from: {_fmt(areas)}",
        "  Note: figures come from public search-result snippets (title/snippet text); listing",
        "  pages were not opened, so values may be out of date — verify on the source page.",
        *licence_lines(live),
    ]


LICENCE_NOTE: tuple[str, ...] = (
    "  Advertisement licences: licence numbers are not visible in search snippets; verify each",
    "  listing with REGA's advertisement licence inquiry before acting.",
)


def licence_lines(listings: list[CleanedListing]) -> list[str]:
    """The run-level REGA licence note, plus how many listings showed a number.

    Args:
        listings: Live cleaned listings.

    Returns:
        Report lines.
    """
    shown = sum(listing.ad_licence_number is not None for listing in listings)
    extra = (
        [f"  {shown} listing(s) show a licence number in the listing text (kept as text, not verified)."]
        if shown
        else []
    )
    return [*LICENCE_NOTE, *extra]


def market_summary(state: AgentState) -> str:
    """"Market analysis" paragraph built in code from the benchmark data.

    Only districts with a usable benchmark are named (display names, e.g.
    "Al Malqa"); districts with too few listings get one counting sentence.
    No LLM-written district claims.

    Args:
        state: State after the analyst.

    Returns:
        The paragraph.
    """
    usable, insufficient = split_benchmarks(state.district_benchmarks, state.districts)
    undervalued = set(state.undervalued_listing_ids)
    sentences: list[str] = []
    for district, value in usable.items():
        in_run = [item for item in state.cleaned_listings if item.district == district]
        below = sum(item.listing_id in undervalued for item in in_run)
        outliers = sum(item.is_price_outlier for item in in_run)
        sentence = (
            f"{display_name(district)}: benchmark {value:,.0f} SAR/m² ({benchmark_basis(state, district)}); "
            f"{len(in_run)} listing(s) in this run, {below} at least "
            f"{state.undervalued_threshold_pct:g}% below the benchmark"
        )
        sentences.append(sentence + (f", {outliers} flagged as price outliers." if outliers else "."))
    if not usable:
        sentences.append("No selected district had enough listings for a benchmark.")
    elif insufficient:
        sentences.append(f"{len(insufficient)} other selected district(s) had too few listings for a benchmark.")
    return " ".join(sentences)


def benchmark_basis(state: AgentState, district: str) -> str:
    """How a district's benchmark was computed, e.g. "median of 12 live listings, outliers excluded".

    Args:
        state: State after the analyst.
        district: A district with a benchmark.

    Returns:
        The description (count omitted if unknown).
    """
    source = "demo" if state.use_mock_data else "live"
    count = state.benchmark_listing_counts.get(district)
    listings = f"{count} {source} listings" if count is not None else f"{source} listings"
    return f"median of {listings}, outliers excluded"


def discount_label(listing: CleanedListing, benchmarks: dict[str, float]) -> str:
    """" (46% below median)" for a listing with a benchmark, else "".

    Args:
        listing: A cleaned listing.
        benchmarks: District → benchmark median.

    Returns:
        The label, computed with the shared quant_tools rule.
    """
    benchmark = benchmarks.get(listing.district)
    if not benchmark:
        return ""
    return f" ({compute_undervalue_discount(listing.price_per_sqm, benchmark):.0f}% below median)"


def opportunity_lines(
    listing_ids: list[str], cleaned: list[CleanedListing], benchmarks: dict[str, float] | None = None
) -> list[str]:
    """One entry per undervalued listing: real id first, URL on its own line.

    Args:
        listing_ids: Undervalued listing ids from the analyst.
        cleaned: Cleaned listings (for district, price and URL).
        benchmarks: District → benchmark median, to show each discount.

    Returns:
        Report lines; ["  None"] when there are no opportunities.
    """
    if not listing_ids:
        return ["  None"]
    by_id = {listing.listing_id: listing for listing in cleaned}
    lines: list[str] = []
    for listing_id in listing_ids:
        listing = by_id.get(listing_id)
        if listing is None:
            lines.append(f"  {display_listing_id(listing_id)}")
            continue
        lines.append(
            f"  {display_listing_id(listing.listing_id)} — {_district_label(listing.district)} · "
            f"{listing.property_type} · {listing.price_per_sqm:,.0f} SAR/m²"
            f"{discount_label(listing, benchmarks or {})} · {source_label(listing)}"
        )
        if listing.source_url:
            lines.append(f"    Source: {listing.source_url}")
    return lines


def benchmark_lines(state: AgentState) -> list[str]:
    """Benchmark rows; districts without a usable benchmark are never named.

    Args:
        state: State after the analyst.

    Returns:
        One line per district with a positive benchmark, plus a count of
        the selected districts that had too few listings.
    """
    usable, insufficient = split_benchmarks(state.district_benchmarks, state.districts)
    lines = [
        f"  {_district_label(d)}: {v:,.0f} ({benchmark_basis(state, d)})" for d, v in usable.items()
    ] or ["  None"]
    if insufficient:
        lines.append(f"  ({len(insufficient)} selected district(s) had too few listings for a benchmark.)")
    return lines


COMMENTARY_LABEL = "Written by the LLM from the computed figures above (fact-checked: no new numbers, no listing picks)."


def commentary_lines(state: AgentState) -> list[str]:
    """ANALYST COMMENTARY section: the fact-checked LLM text, clearly labeled.

    Args:
        state: State after the analyst.

    Returns:
        Report lines; says so when there is no commentary.
    """
    if not state.analysis_summary:
        return ["None (commentary off, failed, or rejected by the fact check)."]
    return [COMMENTARY_LABEL, state.analysis_summary]


def build_investment_report(state: AgentState) -> str:
    """Assemble the final report from all agent outputs.

    Args:
        state: Fully populated state after Analyst and Risk.

    Returns:
        The report text.
    """
    funnel = funnel_line(state.data_funnel)
    lines = [
        RULE,
        "RIYADH REAL ESTATE INVESTMENT INTELLIGENCE REPORT",
        f"Run ID: {state.run_id}",
        f"Generated: {state.created_at}",
        RULE,
        "",
        "MARKET ANALYSIS",
        "───────────────",
        market_summary(state),
        "",
        "DISTRICT BENCHMARKS (median SAR/m²)",
        "────────────────────────────────────",
        *benchmark_lines(state),
        "",
        "INVESTMENT OPPORTUNITIES",
        "────────────────────────",
        f"Undervalued listings identified: {len(state.undervalued_listing_ids)}",
        f"Rule: at least {state.undervalued_threshold_pct:g}% below the district median, "
        "not a flagged outlier (decided in code).",
        "Listings:",
        *opportunity_lines(state.undervalued_listing_ids, state.cleaned_listings, state.district_benchmarks),
        "",
        "ANALYST COMMENTARY",
        "──────────────────",
        *commentary_lines(state),
        "",
        "COMPLIANCE SUMMARY",
        "──────────────────",
        state.compliance_report,
        "",
        "DATA SOURCE",
        "───────────",
        *data_source_lines(state),
        "",
        f"TOTAL LISTINGS PROCESSED: {len(state.cleaned_listings)}",
        *([f"DATA FUNNEL: {funnel}"] if funnel else []),
        RULE,
    ]
    return "\n".join(lines)


def no_data_reason(state: AgentState) -> str | None:
    """Why a run has no data, when sourcing itself came back empty.

    Args:
        state: State after sourcing/cleaning.

    Returns:
        The sourcing report's reason (e.g. "search returned 0 results")
        when nothing was found, else None (cleaning's drop reasons, shown
        in the funnel, explain the rest).
    """
    if state.data_funnel.get("found", 0):
        return None
    reason = state.sourcing_report.get("reason")
    return str(reason) if reason else None


def build_no_data_report(state: AgentState) -> str:
    """Short report for a run that produced no usable listings.

    Args:
        state: State after cleaning, with its data funnel.

    Returns:
        The report text.
    """
    scope = ", ".join(_district_label(d) for d in state.districts) or "default districts"
    lines = [
        RULE,
        "RIYADH REAL ESTATE INVESTMENT INTELLIGENCE REPORT",
        f"Run ID: {state.run_id}",
        RULE,
        "",
        "NO USABLE LISTINGS",
        "──────────────────",
        f"Districts: {scope}",
        funnel_line(state.data_funnel) or "No listings were sourced.",
        *([f"Reason: {reason}"] if (reason := no_data_reason(state)) else []),
        "Analysis, risk assessment and report generation were skipped (no LLM calls).",
        RULE,
    ]
    return "\n".join(lines)
