"""Non-Saudi ownership zones: per-district status, deliberately unverified.

The law allowing non-Saudi real estate ownership has been in force since
January 2026; ownership is allowed only inside zones designated by REGA (the
Real Estate General Authority) on its zone map. This project does not hold
that map, so it never claims a district is inside or outside a zone: every
district's status is "unverified" until someone checks REGA's zone map.

To record a checked district later, add a status value with its source here;
until then ``zone_status`` returns "unverified" for every district.
"""

from __future__ import annotations

from typing import Literal

from src.core.districts import display_name

ZoneStatus = Literal["unverified"]

# District → status. Every known district starts unverified (never inside/outside).
ZONE_STATUS: dict[str, ZoneStatus] = {
    "Olaya": "unverified",
    "Al_Malqa": "unverified",
    "Al_Nakheel": "unverified",
    "Al_Rawdah": "unverified",
    "KAFD": "unverified",
    "Al_Naseem": "unverified",
    "Al_Shifa": "unverified",
    "Al_Wurud": "unverified",
}

OWNERSHIP_NOTE: str = (
    "Non-Saudi ownership: the law allowing non-Saudi ownership has been in force since January 2026; "
    "ownership is allowed only inside REGA-designated zones. Check REGA's zone map for the exact district."
)


def zone_status(district: str) -> ZoneStatus:
    """Zone status of a district (always "unverified" unless recorded above).

    Args:
        district: Canonical district id.

    Returns:
        The recorded status, defaulting to "unverified".
    """
    return ZONE_STATUS.get(district, "unverified")


def ownership_note(districts: list[str]) -> str:
    """Neutral market-level note on non-Saudi ownership for a run.

    Args:
        districts: Canonical districts of the run's listings.

    Returns:
        The note, with each district's (unverified) zone status.
    """
    statuses = ", ".join(f"{display_name(name)}: {zone_status(name)}" for name in sorted(set(districts)))
    return f"{OWNERSHIP_NOTE} Zone status in this run — {statuses}." if statuses else OWNERSHIP_NOTE
