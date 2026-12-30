"""Analytics API endpoints backing the React dashboard.

Read-only. All aggregation happens in SQL inside ``AnalyticsRepository``;
handlers only validate input, call the repository and shape responses.
"""

from __future__ import annotations

from contextlib import AbstractContextManager
from datetime import timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path, Query

from src.api.dependencies import get_analytics_repository
from src.api.errors import endpoint_scope
from src.api.schemas.analytics import (
    BUCKET_INTERVALS,
    AnalyticsListing,
    DataMode,
    DistrictOption,
    DistrictPriceSeries,
    DistrictsResponse,
    GroupedPriceHistoryResponse,
    HeatmapCell,
    HeatmapResponse,
    KPIResponse,
    ListingDetail,
    ListingsPage,
    MetaResponse,
    PriceBucket,
    PriceHistoryGroupBy,
    PriceHistoryPoint,
    PriceHistoryResponse,
)
from src.core.config import get_settings
from src.core.exceptions import InvalidQueryError, ResourceNotFoundError
from src.core.logging_setup import get_logger
from src.mcp_servers.postgres_server.analytics_repository import AnalyticsRepository

logger = get_logger(__name__)
router = APIRouter(prefix="/api/v1/analytics", tags=["analytics"])

MAX_HISTORY_DAYS = 365
MAX_PAGE_SIZE = 200
MAX_OFFSET = 10_000

Repo = Annotated[AnalyticsRepository, Depends(get_analytics_repository)]
DistrictParam = Annotated[
    str | None,
    Query(pattern=r"^[A-Za-z][A-Za-z_]{1,63}$", description="Canonical district, e.g. Al_Malqa"),
]
DataModeParam = Annotated[
    DataMode,
    Query(description="live (default) = real runs only, demo = mock runs + seeded history, all = both"),
]
ListingIdParam = Annotated[
    str, Path(pattern=r"^[A-Za-z0-9._-]{1,64}$", description="Listing id, e.g. RYD-0001")
]
PropertyTypeParam = Annotated[
    str | None,
    Query(pattern=r"^[a-z][a-z_]{1,31}$", description="e.g. villa, apartment, land"),
]


def _is_mock(data_mode: DataMode) -> bool | None:
    """Map the data_mode query value to the repository's is_mock filter.

    Args:
        data_mode: "live", "demo" or "all".

    Returns:
        False for live, True for demo, None for all.
    """
    return {"live": False, "demo": True, "all": None}[data_mode]


def _endpoint_scope(endpoint: str, query_params: dict[str, Any]) -> AbstractContextManager[None]:
    """Shared request logging / error mapping bound to this router's logger.

    Args:
        endpoint: Endpoint name for structured logs.
        query_params: Validated query parameters for structured logs.

    Returns:
        The context manager from ``src.api.errors.endpoint_scope``.
    """
    return endpoint_scope(logger, endpoint, query_params, "Analytics data store is unavailable")


@router.get("/kpis", response_model=KPIResponse)
async def get_kpis(repo: Repo, data_mode: DataModeParam = "live") -> KPIResponse:
    """Headline KPIs over the latest snapshot of every listing.

    Args:
        repo: Injected analytics repository.
        data_mode: live (default), demo or all.

    Returns:
        KPIResponse; zero counts and null median on an empty database.
    """
    with _endpoint_scope("kpis", {"data_mode": data_mode}):
        kpis = await repo.get_kpis(is_mock=_is_mock(data_mode))
        return KPIResponse(**kpis, undervalued_threshold_pct=get_settings().undervalued_discount)


@router.get("/heatmap", response_model=HeatmapResponse)
async def get_heatmap(repo: Repo, data_mode: DataModeParam = "live") -> HeatmapResponse:
    """Median price/m² grid by district and property type.

    Args:
        repo: Injected analytics repository.
        data_mode: live (default), demo or all.

    Returns:
        HeatmapResponse with cells plus the distinct axis labels.
    """
    with _endpoint_scope("heatmap", {"data_mode": data_mode}):
        rows = await repo.get_price_heatmap(is_mock=_is_mock(data_mode))
        cells = [HeatmapCell.model_validate(c) for c in rows]
        return HeatmapResponse(
            cells=cells,
            districts=sorted({c.district for c in cells}),
            property_types=sorted({c.property_type for c in cells}),
        )


@router.get("/price-history", response_model=PriceHistoryResponse | GroupedPriceHistoryResponse)
async def get_price_history(
    repo: Repo,
    district: DistrictParam = None,
    days: Annotated[int, Query(ge=1, le=MAX_HISTORY_DAYS)] = 90,
    bucket: PriceBucket = "1d",
    group_by: Annotated[
        PriceHistoryGroupBy | None,
        Query(description="'district' returns one series per district (single query)"),
    ] = None,
    data_mode: DataModeParam = "live",
) -> PriceHistoryResponse | GroupedPriceHistoryResponse:
    """Median price/m² time series bucketed with TimescaleDB ``time_bucket``.

    Args:
        repo: Injected analytics repository.
        district: Optional district filter; all districts when omitted.
        days: Look-back window in days (1–365).
        bucket: Bucket width: 1h, 6h, 1d or 7d.
        group_by: Set to ``district`` for one series per district.
        data_mode: live (default), demo or all.

    Returns:
        PriceHistoryResponse (one series), or GroupedPriceHistoryResponse
        when ``group_by`` is set. Points are ordered oldest first.
    """
    params = {"district": district, "days": days, "bucket": bucket, "group_by": group_by, "data_mode": data_mode}
    with _endpoint_scope("price_history", params):
        interval = _bucket_interval(bucket, days)
        if group_by is None:
            rows = await repo.get_price_history(
                district=district, days=days, bucket=interval, is_mock=_is_mock(data_mode)
            )
            return PriceHistoryResponse(
                district=district,
                days=days,
                bucket=bucket,
                points=[PriceHistoryPoint.model_validate(r) for r in rows],
            )
        series = await repo.get_grouped_price_history(
            district=district, days=days, bucket=interval, is_mock=_is_mock(data_mode)
        )
        return GroupedPriceHistoryResponse(
            district=district,
            days=days,
            bucket=bucket,
            group_by=group_by,
            series=[DistrictPriceSeries.model_validate(item) for item in series],
        )


def _bucket_interval(bucket: PriceBucket, days: int) -> timedelta:
    """Resolve a bucket label, rejecting buckets wider than the window.

    Args:
        bucket: Bucket label from the query string.
        days: Look-back window in days.

    Returns:
        The bucket width as a timedelta.

    Raises:
        InvalidQueryError: If the bucket is wider than the window.
    """
    interval = BUCKET_INTERVALS[bucket]
    if interval.days > days:
        raise InvalidQueryError(
            f"bucket '{bucket}' is wider than the {days}-day window",
            context={"bucket": bucket, "days": str(days)},
        )
    return interval


@router.get("/listings", response_model=ListingsPage)
async def get_listings(
    repo: Repo,
    district: DistrictParam = None,
    property_type: PropertyTypeParam = None,
    undervalued_only: bool = False,
    min_discount_pct: Annotated[float | None, Query(ge=-100, le=100)] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = 50,
    offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0,
    data_mode: DataModeParam = "live",
) -> ListingsPage:
    """Listings scored by discount vs district median, best deals first.

    Args:
        repo: Injected analytics repository.
        district: Optional district filter.
        property_type: Optional property type filter.
        undervalued_only: Only listings at least ``UNDERVALUED_DISCOUNT``
            below their district benchmark (median) that are not flagged as
            price/m² outliers.
        min_discount_pct: Minimum discount vs district median (percent).
        limit: Page size (1–200).
        offset: Rows to skip (0–10000).
        data_mode: live (default), demo or all.

    Returns:
        ListingsPage sorted by discount_vs_district_median_pct descending.
    """
    params = {
        "district": district,
        "property_type": property_type,
        "undervalued_only": undervalued_only,
        "min_discount_pct": min_discount_pct,
        "limit": limit,
        "offset": offset,
        "data_mode": data_mode,
    }
    with _endpoint_scope("listings", params):
        thresholds = [t for t in (min_discount_pct,) if t is not None]
        if undervalued_only:
            thresholds.append(get_settings().undervalued_discount)
        page = await repo.get_scored_listings(
            district=district,
            property_type=property_type,
            min_discount_pct=max(thresholds) if thresholds else None,
            limit=limit,
            offset=offset,
            is_mock=_is_mock(data_mode),
            exclude_outliers=undervalued_only,
        )
        return ListingsPage(
            total=page["total"],
            limit=limit,
            offset=offset,
            items=[AnalyticsListing.model_validate(item) for item in page["items"]],
        )


@router.get("/listings/{listing_id}", response_model=ListingDetail)
async def get_listing(
    repo: Repo, listing_id: ListingIdParam, data_mode: DataModeParam = "live"
) -> ListingDetail:
    """Full detail for one listing (latest snapshot) with its compliance flags.

    Args:
        repo: Injected analytics repository.
        listing_id: Listing identifier.
        data_mode: live (default), demo or all.

    Returns:
        ListingDetail including normalized_at and flag ids / flagged_at.

    Raises:
        HTTPException: 404 if the listing does not exist (or has no
            district / price per m² to score against).
    """
    with _endpoint_scope("listing_detail", {"listing_id": listing_id, "data_mode": data_mode}):
        detail = await repo.get_listing_detail(listing_id, is_mock=_is_mock(data_mode))
        if detail is None:
            raise ResourceNotFoundError(
                f"Listing '{listing_id}' not found", context={"listing_id": listing_id}
            )
        return ListingDetail.model_validate(detail)


@router.get("/meta", response_model=MetaResponse)
async def get_meta(repo: Repo, data_mode: DataModeParam = "live") -> MetaResponse:
    """Filter options (districts and property types) in one call.

    Args:
        repo: Injected analytics repository.
        data_mode: live (default), demo or all.

    Returns:
        MetaResponse with listing counts, each list sorted by name.
    """
    with _endpoint_scope("meta", {"data_mode": data_mode}):
        meta = await repo.get_meta(is_mock=_is_mock(data_mode))
        return MetaResponse.model_validate({**meta, "undervalued_threshold_pct": get_settings().undervalued_discount})


@router.get("/districts", response_model=DistrictsResponse)
async def get_districts(repo: Repo, data_mode: DataModeParam = "live") -> DistrictsResponse:
    """Districts that currently have listings, for filter dropdowns.

    Args:
        repo: Injected analytics repository.
        data_mode: live (default), demo or all.

    Returns:
        DistrictsResponse sorted by district name.
    """
    with _endpoint_scope("districts", {"data_mode": data_mode}):
        rows = await repo.get_districts(is_mock=_is_mock(data_mode))
        return DistrictsResponse(districts=[DistrictOption.model_validate(r) for r in rows])
