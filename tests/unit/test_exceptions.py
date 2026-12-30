"""Unit tests for the custom exception hierarchy."""

from __future__ import annotations

from src.core.exceptions import (
    AdvertisementLicenceError,
    ComplianceError,
    IngestionError,
    KSAAgentError,
    ScrapingRateLimitError,
)


def test_base_exception_message() -> None:
    """KSAAgentError stores the message correctly."""
    error = KSAAgentError("something failed")
    assert error.message == "something failed"
    assert str(error) == "something failed"


def test_exception_with_context() -> None:
    """Context dict is stored and rendered in __str__."""
    error = KSAAgentError("bad listing", context={"listing_id": "RYD-0001"})
    assert error.context == {"listing_id": "RYD-0001"}
    assert "listing_id" in str(error)
    assert "RYD-0001" in str(error)


def test_exception_hierarchy() -> None:
    """AdvertisementLicenceError is an instance of ComplianceError, KSAAgentError, Exception."""
    error = AdvertisementLicenceError("missing REGA advertisement licence")
    assert isinstance(error, ComplianceError)
    assert isinstance(error, KSAAgentError)
    assert isinstance(error, Exception)


def test_scraping_rate_limit_is_ingestion_error() -> None:
    """ScrapingRateLimitError is an instance of IngestionError and KSAAgentError."""
    error = ScrapingRateLimitError("rate limited by source")
    assert isinstance(error, IngestionError)
    assert isinstance(error, KSAAgentError)
