"""Unit tests for the LangGraph master state models."""

from __future__ import annotations

import uuid

import pytest
from pydantic import ValidationError

from src.core.state import AgentState, CleanedListing, ComplianceFlag, RawListing


def test_agent_state_defaults() -> None:
    """AgentState() creates with empty lists and auto-generated run_id/created_at."""
    state = AgentState()
    assert state.raw_listings == []
    assert state.cleaned_listings == []
    assert state.compliance_flags == []
    assert uuid.UUID(state.run_id)
    assert state.created_at


def test_raw_listing_all_optional() -> None:
    """RawListing() with no arguments succeeds since every field is optional."""
    listing = RawListing()
    assert listing.listing_id is None
    assert listing.is_waqf is False


def test_cleaned_listing_price_per_sqm() -> None:
    """CleanedListing with price_sar=1_000_000 and area_sqm=200 yields price_per_sqm=5000.0."""
    listing = CleanedListing(
        listing_id="RYD-0001",
        source_url="https://aqar.sa/listing/ryd-0001",
        title_en="Apartment in Olaya",
        price_sar=1_000_000.0,
        area_sqm=200.0,
        price_per_sqm=1_000_000.0 / 200.0,
        district="Olaya",
        property_type="apartment",
        rera_number=None,
        is_waqf=False,
        is_foreign_ownership_restricted=False,
        normalized_at="2026-06-01T12:00:00+00:00",
    )
    assert listing.price_per_sqm == 5000.0


def test_compliance_flag_severity_values() -> None:
    """Valid Literal severity values are accepted; an invalid value raises ValidationError."""
    flag = ComplianceFlag(
        listing_id="RYD-0001",
        flag_type="price_outlier",
        severity="high",
        description="Suspect — verify",
        flagged_at="2026-06-01T12:00:00+00:00",
    )
    assert flag.severity == "high"

    with pytest.raises(ValidationError):  # retired in 6E.3d (RERA is not the Saudi regulator)
        ComplianceFlag(
            listing_id="RYD-0001",
            flag_type="missing_rera",  # type: ignore[arg-type]
            severity="high",
            description="retired",
            flagged_at="2026-06-01T12:00:00+00:00",
        )

    with pytest.raises(ValidationError):
        ComplianceFlag(
            listing_id="RYD-0001",
            flag_type="price_outlier",
            severity="extreme",  # type: ignore[arg-type]
            description="invalid severity",
            flagged_at="2026-06-01T12:00:00+00:00",
        )


def test_state_run_id_unique() -> None:
    """Two AgentState() instances have different run_ids."""
    state_one = AgentState()
    state_two = AgentState()
    assert state_one.run_id != state_two.run_id
