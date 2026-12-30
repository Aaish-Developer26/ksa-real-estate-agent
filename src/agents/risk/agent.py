"""Implements the Risk and Compliance Agent responsible for regulatory flagging.

Everything here is deterministic: flags come from ``src.tools.compliance_tools``
and the narrative and verdict are built in code, so the report never carries
LLM-written claims about districts, zones or registrations. Figures come from
search snippets, so the verdict always asks the reader to verify each listing.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from pydantic import ValidationError

from src.agents.sourcing.portals import display_listing_id
from src.core.logging_setup import get_logger
from src.core.ownership_zones import ownership_note
from src.core.state import AgentState, CleanedListing, ComplianceFlag
from src.tools.compliance_tools import find_duplicates, run_all_compliance_checks

logger = get_logger(__name__)

SEVERITIES: tuple[str, ...] = ("critical", "high", "medium", "low")

VERDICT_CRITICAL = "Critical red flags (Waqf) — do not proceed with those listings; verify the rest on the source page"
VERDICT_SUSPECT = "Suspect listings found — verify them first, and verify each listing on the source page"
VERDICT_CLEAR = "No automated red flags — verify each listing on the source page"


def assess_listings(listings: list[CleanedListing]) -> tuple[list[ComplianceFlag], list[str]]:
    """Deterministic flags for every listing, plus run-level market notes.

    Args:
        listings: Cleaned listings of the run.

    Returns:
        (validated compliance flags, market notes).
    """
    duplicates = find_duplicates(listings)
    notes = [ownership_note([listing.district for listing in listings])] if listings else []
    flags: list[ComplianceFlag] = []
    for listing in listings:
        for flag_dict in run_all_compliance_checks(
            listing_id=listing.listing_id,
            is_waqf=listing.is_waqf,
            property_type=listing.property_type,
            is_price_outlier=listing.is_price_outlier,
            outlier_reason=listing.outlier_reason,
            duplicate_of=duplicates.get(listing.listing_id),
        ):
            try:
                flags.append(ComplianceFlag(**flag_dict))
            except ValidationError as exc:
                logger.warning("Invalid compliance flag — skipping", extra={"flag": flag_dict, "error": str(exc)})
    return flags, notes


def suspect_lines(listings: list[CleanedListing]) -> list[str]:
    """"Suspect — verify" entries for flagged price/m² outliers.

    Args:
        listings: Cleaned listings of the run.

    Returns:
        One line per outlier (id and reason), URL on its own line.
    """
    lines: list[str] = []
    for listing in listings:
        if not listing.is_price_outlier:
            continue
        lines.append(f"  {display_listing_id(listing.listing_id)} — suspect, verify: {listing.outlier_reason}")
        if listing.source_url:
            lines.append(f"    Source: {listing.source_url}")
    return lines


def severity_counts(flags: list[ComplianceFlag]) -> dict[str, int]:
    """Flags per severity, every severity present.

    Args:
        flags: Compliance flags.

    Returns:
        severity → count.
    """
    counts: Counter[str] = Counter(str(flag.severity) for flag in flags)
    return {severity: counts.get(severity, 0) for severity in SEVERITIES}


def recommendation(counts: dict[str, int]) -> str:
    """Deterministic verdict, worded for snippet-only data.

    Args:
        counts: Flags per severity.

    Returns:
        One of ``VERDICT_CRITICAL``, ``VERDICT_SUSPECT`` or ``VERDICT_CLEAR``.
    """
    if counts["critical"]:
        return VERDICT_CRITICAL
    return VERDICT_SUSPECT if counts["high"] or counts["medium"] else VERDICT_CLEAR


def narrative(listing_count: int, flags: list[ComplianceFlag], counts: dict[str, int]) -> str:
    """Deterministic compliance paragraph ending with the verdict.

    Args:
        listing_count: Listings assessed.
        flags: Compliance flags.
        counts: Flags per severity.

    Returns:
        The paragraph.
    """
    types = Counter(flag.flag_type for flag in flags)
    found = ", ".join(f"{name.replace('_', ' ')} ({count})" for name, count in types.most_common()) or "none"
    return (
        f"Automated checks on {listing_count} listings built from search-result snippets raised "
        f"{len(flags)} flags ({counts['critical']} critical, {counts['high']} high, {counts['medium']} medium, "
        f"{counts['low']} low). Flags found: {found}. Verdict: {recommendation(counts)}."
    )


def build_compliance_report(
    state: AgentState, flags: list[ComplianceFlag], counts: dict[str, int], notes: list[str]
) -> str:
    """Compliance section text: counts, suspects, market notes, narrative.

    Args:
        state: Pipeline state.
        flags: Compliance flags.
        counts: Flags per severity.
        notes: Market-level notes.

    Returns:
        The compliance report.
    """
    critical = [display_listing_id(f.listing_id) + f": {f.description}" for f in flags if f.severity == "critical"]
    suspects = suspect_lines(state.cleaned_listings)
    return "\n".join(
        [
            f"Total listings assessed: {len(state.cleaned_listings)}",
            f"Compliance flags raised: {len(flags)}",
            f"Critical: {counts['critical']} | High: {counts['high']} | "
            f"Medium: {counts['medium']} | Low: {counts['low']}",
            "",
            f"Critical issues: {'; '.join(critical[:3]) if critical else 'None'}",
            "",
            "Suspect — verify:",
            *(suspects or ["  None"]),
            *(["", "Market notes:", *(f"  {note}" for note in notes)] if notes else []),
            "",
            narrative(len(state.cleaned_listings), flags, counts),
        ]
    )


async def risk_node(state: AgentState) -> dict[str, Any]:
    """Execute the Risk and Compliance Agent node (deterministic, no LLM call).

    Args:
        state: AgentState with cleaned_listings and district_benchmarks.

    Returns:
        Partial state update with compliance_flags, compliance_report and
        market_notes.
    """
    if not state.cleaned_listings:
        logger.warning("No cleaned listings for risk assessment")
        return {"current_phase": "risk_complete", "compliance_flags": [], "compliance_report": "No listings to assess."}

    flags, notes = assess_listings(state.cleaned_listings)
    counts = severity_counts(flags)
    logger.info(
        "Risk agent complete",
        extra={"run_id": state.run_id, "flags": len(flags), "severity_counts": counts, "market_notes": len(notes)},
    )
    return {
        "compliance_flags": flags,
        "compliance_report": build_compliance_report(state, flags, counts, notes),
        "market_notes": notes,
        "current_phase": "risk_complete",
    }
