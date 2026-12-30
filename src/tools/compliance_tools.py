"""Deterministic compliance and regulatory checking tools.

Pure deterministic Python. No LLM calls. No I/O. All inputs are
primitive Python types (or cleaned listings, for the run-level helpers).

Flags are raised only on evidence in the data:

* Waqf (critical), commercial VAT (low), statistical price outliers and
  duplicate listings (medium, "suspect — verify").
* Advertisement licences (REGA) are not visible in search snippets, so no
  per-listing licence flag is raised; the report carries one run-level note
  telling the reader to verify each listing with REGA's licence inquiry.
* Non-Saudi ownership zones are a market-level note (see
  ``src.core.ownership_zones``); no district is ever claimed to be inside or
  outside a zone.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timezone
from typing import Any

from src.core.state import CleanedListing

COMMERCIAL_PROPERTY_TYPES: set[str] = {"commercial"}

def _now_iso() -> str:
    """Return the current UTC timestamp as an ISO 8601 string."""
    return datetime.now(timezone.utc).isoformat()


def _flag(listing_id: str, flag_type: str, severity: str, description: str) -> dict[str, Any]:
    """Build one compliance flag dict.

    Args:
        listing_id: The listing the flag applies to.
        flag_type: ComplianceFlag.flag_type value.
        severity: low | medium | high | critical.
        description: Human-readable explanation.

    Returns:
        The flag dict, stamped with the current time.
    """
    return {
        "listing_id": listing_id,
        "flag_type": flag_type,
        "severity": severity,
        "description": description,
        "flagged_at": _now_iso(),
    }


def check_waqf_status(
    listing_id: str,
    is_waqf: bool,
) -> dict[str, Any] | None:
    """Return a critical compliance flag if the listing is a Waqf property.

    Waqf properties are Islamic endowments and are legally non-transferable.

    Args:
        listing_id: The listing being checked.
        is_waqf: Whether the listing is flagged as Waqf.

    Returns:
        A critical compliance flag dict if is_waqf is True, else None.
    """
    if not is_waqf:
        return None
    return _flag(
        listing_id,
        "waqf_property",
        "critical",
        "Listing is a Waqf (Islamic endowment) property and cannot be legally sold or transferred.",
    )


def check_price_outlier(
    listing_id: str, is_price_outlier: bool, reason: str | None
) -> dict[str, Any] | None:
    """Mark a statistical price/m² outlier as "suspect — verify".

    Args:
        listing_id: The listing being checked.
        is_price_outlier: Cleaning flagged the listing's price/m².
        reason: Why it was flagged.

    Returns:
        A medium severity ``price_outlier`` flag, or None.
    """
    if not is_price_outlier:
        return None
    return _flag(listing_id, "price_outlier", "medium", f"Suspect — verify: {reason or 'price/m² outlier'}.")


def check_duplicate(listing_id: str, duplicate_of: str | None) -> dict[str, Any] | None:
    """Flag a listing that repeats another listing's price, area and district.

    Args:
        listing_id: The listing being checked.
        duplicate_of: The earlier listing it repeats, if any.

    Returns:
        A medium severity ``duplicate_listing`` flag, or None.
    """
    if duplicate_of is None:
        return None
    return _flag(
        listing_id,
        "duplicate_listing",
        "medium",
        f"Same price, area and district as {duplicate_of} — possibly the same property listed twice.",
    )


def check_vat_applicability(
    listing_id: str,
    property_type: str,
) -> dict[str, Any] | None:
    """Flag commercial listings for 15% VAT applicability.

    Args:
        listing_id: The listing being checked.
        property_type: Normalized property type.

    Returns:
        A low severity informational flag for commercial properties,
        else None.
    """
    if property_type not in COMMERCIAL_PROPERTY_TYPES:
        return None
    return _flag(listing_id, "vat_applicable", "low", "Commercial property is subject to 15% VAT.")


def find_duplicates(listings: Sequence[CleanedListing]) -> dict[str, str]:
    """Listings that repeat an earlier one's district, price and area.

    Args:
        listings: Cleaned listings of one run, in sourcing order.

    Returns:
        listing_id → the first listing_id with the same (district, price,
        area); the first of each group is not included.
    """
    first_by_key: dict[tuple[str, int, int], str] = {}
    duplicates: dict[str, str] = {}
    for listing in listings:
        key = (listing.district, round(listing.price_sar), round(listing.area_sqm))
        first = first_by_key.setdefault(key, listing.listing_id)
        if first != listing.listing_id:
            duplicates[listing.listing_id] = first
    return duplicates


def run_all_compliance_checks(
    listing_id: str,
    is_waqf: bool,
    property_type: str,
    *,
    is_price_outlier: bool = False,
    outlier_reason: str | None = None,
    duplicate_of: str | None = None,
) -> list[dict[str, Any]]:
    """Run all compliance checks for a single listing.

    Args:
        listing_id: The listing being checked.
        is_waqf: Whether the listing is flagged as Waqf.
        property_type: Normalized property type.
        is_price_outlier: Cleaning flagged the listing's price/m².
        outlier_reason: Why it was flagged.
        duplicate_of: Earlier listing with the same price, area, district.

    Returns:
        List of compliance flag dicts (may be empty if listing is clean).
    """
    checks = [
        check_waqf_status(listing_id, is_waqf),
        check_price_outlier(listing_id, is_price_outlier, outlier_reason),
        check_duplicate(listing_id, duplicate_of),
        check_vat_applicability(listing_id, property_type),
    ]
    return [flag for flag in checks if flag is not None]
