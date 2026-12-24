"""Plain-text investment report assembly (pure functions, no LLM, no I/O)."""

from __future__ import annotations

from typing import Any

from src.core.state import AgentState, CleanedListing

RULE = "═══════════════════════════════════════════════════"

DROP_REASON_LABELS: dict[str, str] = {
    "non_listing_url": "non-listing URL",
    "missing_price": "missing price",
    "missing_area": "missing area",
    "unknown_district": "unknown district",
    "out_of_scope": "outside selected districts",
    "failed_validation": "failed validation",
}


def _district_label(district: str) -> str:
    """"Al_Malqa" → "Al Malqa"."""
    return district.replace("_", " ")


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
    return f"Found {funnel.get('found', 0)} → valid {funnel.get('valid', 0)}{detail}"


def opportunity_lines(listing_ids: list[str], cleaned: list[CleanedListing]) -> list[str]:
    """One entry per undervalued listing: real id first, URL on its own line.

    Args:
        listing_ids: Undervalued listing ids from the analyst.
        cleaned: Cleaned listings (for district, price and URL).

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
            lines.append(f"  {listing_id}")
            continue
        lines.append(
            f"  {listing.listing_id} — {_district_label(listing.district)} · "
            f"{listing.property_type} · {listing.price_per_sqm:,.0f} SAR/m²"
        )
        if listing.source_url:
            lines.append(f"    Source: {listing.source_url}")
    return lines


def build_investment_report(state: AgentState) -> str:
    """Assemble the final report from all agent outputs.

    Args:
        state: Fully populated state after Analyst and Risk.

    Returns:
        The report text.
    """
    usable, insufficient = split_benchmarks(state.district_benchmarks, state.districts)
    benchmark_lines = [f"  {_district_label(d)}: {v:,.0f}" for d, v in usable.items()] or ["  None"]
    insufficient_block = (
        ["", "INSUFFICIENT DATA", "─────────────────", *(f"  {_district_label(d)}" for d in insufficient)]
        if insufficient
        else []
    )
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
        state.analysis_summary,
        "",
        "DISTRICT BENCHMARKS (SAR/m²)",
        "─────────────────────────────",
        *benchmark_lines,
        *insufficient_block,
        "",
        "INVESTMENT OPPORTUNITIES",
        "────────────────────────",
        f"Undervalued listings identified: {len(state.undervalued_listing_ids)}",
        "Listings:",
        *opportunity_lines(state.undervalued_listing_ids, state.cleaned_listings),
        "",
        "COMPLIANCE SUMMARY",
        "──────────────────",
        state.compliance_report,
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
