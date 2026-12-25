"""Implements the Risk and Compliance Agent responsible for regulatory flagging.

All flags come from deterministic rules (``src.tools.compliance_tools``);
the LLM only writes a short narrative paragraph from the flag counts.
"""

from __future__ import annotations

import json
from collections import Counter
from typing import Any

from pydantic import ValidationError

from src.agents.sourcing.portals import display_listing_id
from src.core import llm
from src.core.config import get_settings
from src.core.logging_setup import get_logger
from src.core.state import AgentState, CleanedListing, ComplianceFlag
from src.tools.compliance_tools import (
    find_duplicates,
    foreign_ownership_note,
    foreign_ownership_scope,
    run_all_compliance_checks,
)

logger = get_logger(__name__)

SEVERITIES: tuple[str, ...] = ("critical", "high", "medium", "low")


def assess_listings(listings: list[CleanedListing]) -> tuple[list[ComplianceFlag], list[str]]:
    """Deterministic flags for every listing, plus run-level market notes.

    Args:
        listings: Cleaned listings of the run.

    Returns:
        (validated compliance flags, market notes).
    """
    duplicates = find_duplicates(listings)
    scope = foreign_ownership_scope(listings)
    notes = [foreign_ownership_note(listings)] if scope == "all" else []
    flags: list[ComplianceFlag] = []
    for listing in listings:
        for flag_dict in run_all_compliance_checks(
            listing_id=listing.listing_id,
            rera_number=listing.rera_number,
            is_waqf=listing.is_waqf,
            district=listing.district,
            property_type=listing.property_type,
            is_foreign_ownership_restricted=listing.is_foreign_ownership_restricted,
            from_snippet=listing.portal is not None,
            is_price_outlier=listing.is_price_outlier,
            outlier_reason=listing.outlier_reason,
            duplicate_of=duplicates.get(listing.listing_id),
            include_foreign_flag=scope == "some",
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
    """Deterministic go / no-go from the flag counts.

    Args:
        counts: Flags per severity.

    Returns:
        "DO NOT PROCEED", "PROCEED WITH CAUTION" or "CLEAR TO PROCEED".
    """
    if counts["critical"]:
        return "DO NOT PROCEED"
    return "PROCEED WITH CAUTION" if counts["high"] or counts["medium"] else "CLEAR TO PROCEED"


def fallback_narrative(listing_count: int, flags: list[ComplianceFlag], counts: dict[str, int]) -> str:
    """Narrative used when the LLM summary is unavailable.

    Args:
        listing_count: Listings assessed.
        flags: Compliance flags.
        counts: Flags per severity.

    Returns:
        A short deterministic paragraph.
    """
    types = Counter(flag.flag_type for flag in flags)
    top = ", ".join(f"{name.replace('_', ' ')} ({count})" for name, count in types.most_common(3)) or "none"
    return (
        f"Compliance assessment of {listing_count} listings identified {len(flags)} flags: "
        f"{counts['critical']} critical, {counts['high']} high, {counts['medium']} medium, "
        f"{counts['low']} low. Most common: {top}. Recommendation: {recommendation(counts)}."
    )


async def llm_narrative(state: AgentState, flags: list[ComplianceFlag], counts: dict[str, int], notes: list[str]) -> str:
    """Short LLM-written compliance paragraph; deterministic text on failure.

    Args:
        state: Pipeline state (listings, benchmarks).
        flags: Compliance flags.
        counts: Flags per severity.
        notes: Market-level notes.

    Returns:
        The narrative paragraph.
    """
    summary = {
        "total_listings": len(state.cleaned_listings),
        "total_flags": len(flags),
        **{f"{severity}_count": count for severity, count in counts.items()},
        "flag_types": dict(Counter(flag.flag_type for flag in flags)),
        "suspect_listings": sum(listing.is_price_outlier for listing in state.cleaned_listings),
        "market_notes": notes,
        "recommendation": recommendation(counts),
    }
    messages = [
        {
            "role": "system",
            "content": (
                "You are a Saudi real estate compliance specialist. Write a concise 3-5 sentence "
                "compliance summary. Be direct and professional. No bullet points. 'rera_unverified' "
                "means the search snippet showed no RERA number (unverified, not proven missing)."
            ),
        },
        {
            "role": "user",
            "content": (
                f"Write a compliance summary for this assessment:\n{json.dumps(summary, indent=2)}\n\n"
                f"Districts with a benchmark: {sorted(state.district_benchmarks)}\n"
                "End with the given recommendation."
            ),
        },
    ]
    try:
        response = await llm.acompletion(
            model=get_settings().litellm_model, messages=messages, temperature=0.2, max_tokens=300
        )
        return (response.choices[0].message.content or "").strip()
    except Exception as exc:
        logger.warning("LLM narrative failed — using deterministic report", exc_info=True, extra={"error": str(exc)})
        return fallback_narrative(len(state.cleaned_listings), flags, counts)


def build_compliance_report(
    state: AgentState, flags: list[ComplianceFlag], counts: dict[str, int], notes: list[str], narrative: str
) -> str:
    """Compliance section text: counts, suspects, market notes, narrative.

    Args:
        state: Pipeline state.
        flags: Compliance flags.
        counts: Flags per severity.
        notes: Market-level notes.
        narrative: Narrative paragraph.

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
            narrative,
        ]
    )


async def risk_node(state: AgentState) -> dict[str, Any]:
    """Execute the Risk and Compliance Agent node.

    Uses deterministic compliance_tools.py for all flag generation.
    LLM is used only for the final narrative summary (not flag logic).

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
    narrative = await llm_narrative(state, flags, counts, notes)
    logger.info(
        "Risk agent complete",
        extra={"run_id": state.run_id, "flags": len(flags), "severity_counts": counts, "market_notes": len(notes)},
    )
    return {
        "compliance_flags": flags,
        "compliance_report": build_compliance_report(state, flags, counts, notes, narrative),
        "market_notes": notes,
        "current_phase": "risk_complete",
    }
