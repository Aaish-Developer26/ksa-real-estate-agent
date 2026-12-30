"""Pydantic v2 response models for the ``/api/v1/analytics`` router.

All monetary values are raw SAR; all unit prices are SAR per m².
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

PriceBucket = Literal["1h", "6h", "1d", "7d"]
PriceHistoryGroupBy = Literal["district"]
DataMode = Literal["live", "demo", "all"]

BUCKET_INTERVALS: dict[str, timedelta] = {
    "1h": timedelta(hours=1),
    "6h": timedelta(hours=6),
    "1d": timedelta(days=1),
    "7d": timedelta(days=7),
}

Severity = Literal["low", "medium", "high", "critical"]


class KPIResponse(BaseModel):
    """Headline metrics for GET /api/v1/analytics/kpis."""

    total_listings: int = Field(ge=0, description="Unique listings (latest snapshot)")
    districts_covered: int = Field(ge=0)
    median_price_per_sqm: float | None = Field(
        description="Median SAR/m² across all listings; null when empty"
    )
    undervalued_count: int = Field(ge=0)
    undervalued_threshold_pct: float = Field(
        description="Discount vs district median that counts as undervalued"
    )
    high_risk_flag_count: int = Field(
        ge=0, description="Compliance flags with severity high or critical"
    )
    last_run_at: datetime | None = Field(
        description="Completion time of the most recent completed analysis run"
    )
    currency: Literal["SAR"] = "SAR"


class HeatmapCell(BaseModel):
    """One (district, property_type) cell of the price heatmap."""

    district: str
    property_type: str
    median_price_per_sqm: float
    listing_count: int = Field(ge=0)


class HeatmapResponse(BaseModel):
    """Response for GET /api/v1/analytics/heatmap."""

    cells: list[HeatmapCell]
    districts: list[str]
    property_types: list[str]


class PriceHistoryPoint(BaseModel):
    """Median SAR/m² for one time bucket."""

    bucket: datetime = Field(description="Bucket start (UTC)")
    median_price_per_sqm: float
    sample_count: int = Field(ge=0)


class PriceHistoryResponse(BaseModel):
    """Response for GET /api/v1/analytics/price-history."""

    district: str | None = Field(description="Filtered district; null means all")
    days: int
    bucket: PriceBucket
    points: list[PriceHistoryPoint]


class DistrictPriceSeries(BaseModel):
    """One district's bucketed median series."""

    district: str
    points: list[PriceHistoryPoint]


class GroupedPriceHistoryResponse(BaseModel):
    """Response for GET /price-history?group_by=district."""

    district: str | None = Field(description="Filtered district; null means all")
    days: int
    bucket: PriceBucket
    group_by: PriceHistoryGroupBy
    series: list[DistrictPriceSeries]


class ComplianceFlagSummary(BaseModel):
    """Compliance flag attached to a listing by the Risk agent."""

    flag_type: str
    severity: Severity
    description: str | None = None


class AnalyticsListing(BaseModel):
    """Listing scored against its district median price/m²."""

    model_config = ConfigDict(extra="ignore")

    listing_id: str
    run_id: str | None = None
    title_en: str | None = None
    source_url: str | None = None
    price_sar: float | None = None
    area_sqm: float | None = None
    price_per_sqm: float
    district: str
    property_type: str
    is_waqf: bool
    ad_licence_number: str | None = Field(
        default=None, description="Advertisement licence number as shown in the listing text — not verified"
    )
    district_median_price_per_sqm: float | None = Field(
        default=None,
        description="District benchmark: median price/m² of its non-outlier listings "
        "(null when the district has too few listings)",
    )
    benchmark_listing_count: int | None = Field(
        default=None, description="How many listings the district benchmark median uses"
    )
    discount_vs_district_median_pct: float | None = Field(
        default=None,
        description="Positive = below district median (cheaper), negative = above; null without a benchmark",
    )
    is_undervalued: bool = Field(
        description="At least UNDERVALUED_DISCOUNT below the district benchmark and not a flagged outlier"
    )
    is_price_outlier: bool = Field(
        default=False, description="Price/m² is a robust outlier in its district (suspect — verify)"
    )
    outlier_reason: str | None = Field(default=None, description="Why the listing was flagged")
    normalized_at: datetime | None = Field(
        default=None, description="When the Cleaning agent normalised this snapshot"
    )
    compliance_flags: list[ComplianceFlagSummary]


class ComplianceFlagDetail(ComplianceFlagSummary):
    """Compliance flag with its stored id and timestamp."""

    id: int
    flagged_at: datetime | None = None


class ListingDetail(AnalyticsListing):
    """Response for GET /listings/{listing_id}."""

    compliance_flags: list[ComplianceFlagDetail]  # type: ignore[assignment]


class ListingsPage(BaseModel):
    """Paginated response for GET /api/v1/analytics/listings."""

    total: int = Field(ge=0, description="Total rows matching the filters")
    limit: int
    offset: int
    items: list[AnalyticsListing]


class DistrictOption(BaseModel):
    """District entry for filter dropdowns."""

    district: str
    listing_count: int = Field(ge=0)


class DistrictsResponse(BaseModel):
    """Response for GET /api/v1/analytics/districts."""

    districts: list[DistrictOption]


class PropertyTypeOption(BaseModel):
    """Property type entry for filter dropdowns."""

    property_type: str
    listing_count: int = Field(ge=0)


class MetaResponse(BaseModel):
    """Response for GET /api/v1/analytics/meta: all filter options in one call."""

    districts: list[DistrictOption]
    property_types: list[PropertyTypeOption]
    undervalued_threshold_pct: float = Field(
        default=20.0, description="UNDERVALUED_DISCOUNT: discount vs the district median that counts as undervalued"
    )
