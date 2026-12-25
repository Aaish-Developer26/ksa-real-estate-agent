"""Deterministic compliance and regulatory checking tools.

Pure deterministic Python. No LLM calls. No I/O. All inputs are
primitive Python types (or cleaned listings, for the run-level helpers).

Severity is calibrated to evidence:

* A missing RERA number on a listing sourced from a search snippet means
  only that the snippet did not show one: ``rera_unverified`` (low). It is
  raised to high only when the listing also carries a real signal (price
  outlier, duplicate listing). Demo / dataset listings keep ``missing_rera``
  (high), because there the field is authoritative.
* Foreign-ownership restriction is a per-listing flag only when it tells
  listings apart (some in approved zones, some not). When it applies to every
  listing of a run it is a market-level note, not a listing risk.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timezone
from typing import Any, Literal

from src.core.state import CleanedListing

FOREIGN_OWNERSHIP_APPROVED_ZONES: set[str] = {"KAFD", "Diplomatic_Quarter", "DQ"}

COMMERCIAL_PROPERTY_TYPES: set[str] = {"commercial"}

ForeignScope = Literal["none", "some", "all"]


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


def check_rera_compliance(
    listing_id: str,
    rera_number: str | None,
    from_snippet: bool = False,
    signals: Sequence[str] = (),
) -> dict[str, Any] | None:
    """Check RERA registration, calibrated to how much the data can tell.

    Args:
        listing_id: The listing being checked.
        rera_number: The listing's RERA registration number, if any.
        from_snippet: The listing was built from a search-result snippet,
            which rarely shows a RERA number.
        signals: Real risk signals on the listing (e.g. "price outlier"),
            which raise an unverified RERA to high severity.

    Returns:
        None when a RERA number is present; otherwise ``rera_unverified``
        (low, or high with signals) for snippet listings, or
        ``missing_rera`` (high) for dataset listings.
    """
    if rera_number:
        return None
    if not from_snippet:
        return _flag(listing_id, "missing_rera", "high", "Listing is missing a RERA registration number.")
    description = "No RERA number in the search snippet — registration unverified."
    if signals:
        description += f" Raised because of: {', '.join(signals)}."
    return _flag(listing_id, "rera_unverified", "high" if signals else "low", description)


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


def check_foreign_ownership(
    listing_id: str,
    district: str | None,
    is_foreign_ownership_restricted: bool,
) -> dict[str, Any] | None:
    """Flag a listing in a zone restricted to foreign buyers.

    Only used when the restriction differs between the run's listings (see
    ``foreign_ownership_scope``); a buyer-eligibility matter, so medium.

    Args:
        listing_id: The listing being checked.
        district: Standardized district name.
        is_foreign_ownership_restricted: Whether this listing's class is
            restricted for foreign ownership.

    Returns:
        A medium severity flag if the district is not an approved zone and
        the restriction applies, else None.
    """
    if not is_foreign_ownership_restricted or district in FOREIGN_OWNERSHIP_APPROVED_ZONES:
        return None
    return _flag(
        listing_id,
        "foreign_ownership_restricted",
        "medium",
        f"District '{district}' is not an approved zone for foreign ownership.",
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


def is_restricted(district: str | None, is_foreign_ownership_restricted: bool) -> bool:
    """Does the foreign-ownership restriction apply to a listing?

    Args:
        district: Standardized district name.
        is_foreign_ownership_restricted: The listing's restriction flag.

    Returns:
        True if restricted and outside the approved zones.
    """
    return is_foreign_ownership_restricted and district not in FOREIGN_OWNERSHIP_APPROVED_ZONES


def foreign_ownership_scope(listings: Sequence[CleanedListing]) -> ForeignScope:
    """How many of a run's listings the foreign-ownership restriction covers.

    Args:
        listings: Cleaned listings of one run.

    Returns:
        "none", "some" or "all".
    """
    restricted = sum(is_restricted(item.district, item.is_foreign_ownership_restricted) for item in listings)
    if restricted == 0:
        return "none"
    return "all" if restricted == len(listings) else "some"


def foreign_ownership_note(listings: Sequence[CleanedListing]) -> str:
    """Market-level note used when the restriction covers every listing.

    Args:
        listings: Cleaned listings of one run.

    Returns:
        The note text.
    """
    districts = sorted({item.district.replace("_", " ") for item in listings})
    zones = ", ".join(sorted(zone.replace("_", " ") for zone in FOREIGN_OWNERSHIP_APPROVED_ZONES))
    return (
        f"Foreign ownership: none of the analysed districts ({', '.join(districts)}) is an approved "
        f"zone for non-GCC buyers (approved: {zones}). This applies to every listing in this run, "
        "so it is not raised as a per-listing risk."
    )


def run_all_compliance_checks(
    listing_id: str,
    rera_number: str | None,
    is_waqf: bool,
    district: str | None,
    property_type: str,
    is_foreign_ownership_restricted: bool,
    *,
    from_snippet: bool = False,
    is_price_outlier: bool = False,
    outlier_reason: str | None = None,
    duplicate_of: str | None = None,
    include_foreign_flag: bool = True,
) -> list[dict[str, Any]]:
    """Run all compliance checks for a single listing.

    Args:
        listing_id: The listing being checked.
        rera_number: The listing's RERA registration number, if any.
        is_waqf: Whether the listing is flagged as Waqf.
        district: Standardized district name.
        property_type: Normalized property type.
        is_foreign_ownership_restricted: Whether this listing's class is
            restricted for foreign ownership.
        from_snippet: Listing built from a search-result snippet.
        is_price_outlier: Cleaning flagged the listing's price/m².
        outlier_reason: Why it was flagged.
        duplicate_of: Earlier listing with the same price, area, district.
        include_foreign_flag: False when the restriction is a market-level
            note for this run (it applies to every listing).

    Returns:
        List of compliance flag dicts (may be empty if listing is clean).
    """
    signals = [
        *(["price outlier"] if is_price_outlier else []),
        *(["duplicate listing"] if duplicate_of else []),
    ]
    checks = [
        check_rera_compliance(listing_id, rera_number, from_snippet, signals),
        check_waqf_status(listing_id, is_waqf),
        check_foreign_ownership(listing_id, district, is_foreign_ownership_restricted)
        if include_foreign_flag
        else None,
        check_price_outlier(listing_id, is_price_outlier, outlier_reason),
        check_duplicate(listing_id, duplicate_of),
        check_vat_applicability(listing_id, property_type),
    ]
    return [flag for flag in checks if flag is not None]
