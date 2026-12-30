"""Deterministic quantitative analysis tools for district price statistics.

Pure deterministic Python using numpy/scipy. No LLM calls. No I/O.
"""

from __future__ import annotations

import statistics
from collections.abc import Iterable
from typing import Any

import numpy as np
from pydantic import BaseModel, ConfigDict
from scipy import stats


def compute_district_statistics(
    price_per_sqm_values: list[float],
) -> dict[str, float]:
    """Compute descriptive statistics for a district's price/sqm values.

    Args:
        price_per_sqm_values: List of price per sqm floats for a district.

    Returns:
        Dict with keys: mean, median, std_dev, min, max, q1, q3, iqr.
        Returns an empty dict if fewer than 2 values are provided.
    """
    if len(price_per_sqm_values) < 2:
        return {}
    values = np.array(price_per_sqm_values, dtype=float)
    q1, q3 = np.percentile(values, [25, 75])
    return {
        "mean": round(float(np.mean(values)), 2),
        "median": round(float(np.median(values)), 2),
        "std_dev": round(float(np.std(values)), 2),
        "min": round(float(np.min(values)), 2),
        "max": round(float(np.max(values)), 2),
        "q1": round(float(q1), 2),
        "q3": round(float(q3), 2),
        "iqr": round(float(q3 - q1), 2),
    }


def detect_price_outliers(
    price_per_sqm_values: list[float],
    listing_ids: list[str],
    z_score_threshold: float = 3.0,
) -> list[str]:
    """Identify listings with statistically anomalous price/sqm.

    Uses the Z-score method: a value is an outlier if |z| exceeds
    z_score_threshold.

    Args:
        price_per_sqm_values: Price/sqm for each listing.
        listing_ids: Corresponding listing ID for each value.
        z_score_threshold: Z-score cutoff (default 3.0 = 3σ rule).

    Returns:
        List of listing_ids where price/sqm is a statistical outlier.
        Returns an empty list if fewer than 3 values are provided
        (insufficient sample size for a meaningful z-score).
    """
    if len(price_per_sqm_values) < 3:
        return []
    z_scores = stats.zscore(price_per_sqm_values)
    return [
        listing_ids[i]
        for i, z_score in enumerate(z_scores)
        if abs(float(z_score)) > z_score_threshold
    ]


# Modified z-score constants (Iglewicz & Hoaglin): 0.6745 makes the MAD
# comparable to a standard deviation for normal data; 1.253314 does the same
# for the mean absolute deviation, used when more than half the values tie.
_MAD_SCALE: float = 0.6745
_MEAN_AD_SCALE: float = 1.253314


def robust_z_scores(values: list[float]) -> list[float]:
    """Modified z-score of each value: distance from the median in MAD units.

    ``z = 0.6745 * (x - median) / MAD``. When the MAD is 0 (over half the
    values are equal) the mean absolute deviation is used instead
    (``z = (x - median) / (1.253314 * meanAD)``); when that is also 0 every
    value equals the median and every score is 0.

    Args:
        values: Sample values (e.g. a district's price/m²).

    Returns:
        One signed score per value, in input order; empty for empty input.
    """
    if not values:
        return []
    data = np.array(values, dtype=float)
    deviations = data - float(np.median(data))
    mad = float(np.median(np.abs(deviations)))
    if mad > 0:
        return [round(float(z), 3) for z in _MAD_SCALE * deviations / mad]
    mean_ad = float(np.mean(np.abs(deviations)))
    if mean_ad == 0:
        return [0.0] * len(values)
    return [round(float(z), 3) for z in deviations / (_MEAN_AD_SCALE * mean_ad)]


def compute_undervalue_discount(
    listing_price_per_sqm: float,
    district_avg_price_per_sqm: float,
) -> float:
    """Compute percentage discount versus the district average.

    Args:
        listing_price_per_sqm: Listing's price/sqm.
        district_avg_price_per_sqm: District benchmark price/sqm.

    Returns:
        Discount as a positive percentage (e.g., 22.5 means 22.5% below
        average). A negative value means the listing is above average
        (overvalued).
    """
    return round((1 - listing_price_per_sqm / district_avg_price_per_sqm) * 100, 2)


def rank_investment_opportunities(
    listings: list[dict[str, Any]],
    district_benchmarks: dict[str, float],
    min_discount_pct: float = 20.0,
) -> list[dict[str, Any]]:
    """Rank undervalued listings by investment opportunity score.

    Scoring formula: opportunity_score = discount_pct * log(area_sqm + 1)
    — larger discounted properties score higher.

    Args:
        listings: Cleaned listing dicts with price_per_sqm, district,
            area_sqm, and listing_id fields.
        district_benchmarks: District average price/sqm map.
        min_discount_pct: Minimum discount to qualify (default 20%).

    Returns:
        List of opportunity dicts sorted by opportunity_score descending.
        Empty list if no listings meet the threshold.
    """
    opportunities: list[dict[str, Any]] = []
    for listing in listings:
        district = listing.get("district")
        benchmark = district_benchmarks.get(district) if district else None
        price_per_sqm = listing.get("price_per_sqm")
        if not benchmark or price_per_sqm is None:
            continue

        discount_pct = compute_undervalue_discount(price_per_sqm, benchmark)
        if discount_pct < min_discount_pct:
            continue

        area_sqm = listing.get("area_sqm") or 0.0
        opportunity_score = round(discount_pct * float(np.log(area_sqm + 1)), 2)
        opportunities.append(
            {
                "listing_id": listing["listing_id"],
                "district": district,
                "discount_pct": discount_pct,
                "opportunity_score": opportunity_score,
                "price_per_sqm": price_per_sqm,
                "area_sqm": area_sqm,
            }
        )

    opportunities.sort(key=lambda item: item["opportunity_score"], reverse=True)
    return opportunities


# ── District valuation (6E.3e) ──────────────────────────────────────────
# The ONE definition of a district benchmark and of "undervalued", shared by
# the analyst, the report and the analytics API so their numbers match.


class PricePoint(BaseModel):
    """One listing's latest price/m² as seen by the valuation.

    Attributes:
        listing_id: Listing identifier (the latest snapshot wins).
        district: Canonical district name.
        price_per_sqm: Price per m² (SAR).
        is_price_outlier: Flagged as a robust price/m² outlier.
    """

    model_config = ConfigDict(frozen=True)

    listing_id: str
    district: str
    price_per_sqm: float
    is_price_outlier: bool = False


class DistrictBenchmark(BaseModel):
    """A district's price benchmark.

    Attributes:
        median_price_per_sqm: Median price/m² of the listings used.
        listing_count: How many listings the median uses (non-outliers).
    """

    model_config = ConfigDict(frozen=True)

    median_price_per_sqm: float
    listing_count: int


class Valuation(BaseModel):
    """One listing scored against its district benchmark.

    Attributes:
        benchmark: The district benchmark, or None if the district has
            too few listings for one.
        discount_pct: Percent below the benchmark (negative = above), or
            None without a benchmark.
        is_undervalued: Discount at or above the threshold, with a
            benchmark, and not a flagged outlier.
    """

    model_config = ConfigDict(frozen=True)

    benchmark: DistrictBenchmark | None
    discount_pct: float | None
    is_undervalued: bool


def latest_points(stored: Iterable[PricePoint], current: Iterable[PricePoint]) -> list[PricePoint]:
    """Merge stored latest snapshots with a run's listings (the run wins).

    This is exactly the set the dashboard sees once the run is saved.

    Args:
        stored: Latest stored snapshot per listing.
        current: The current run's listings.

    Returns:
        One point per listing id, sorted by listing id.
    """
    merged = {point.listing_id: point for point in stored}
    merged.update({point.listing_id: point for point in current})
    return [merged[key] for key in sorted(merged)]


def district_benchmarks(points: Iterable[PricePoint], min_listings: int) -> dict[str, DistrictBenchmark]:
    """Median price/m² per district over its valid, non-outlier listings.

    Args:
        points: Latest price point per listing (one data mode only).
        min_listings: Non-outlier listings a district needs for a benchmark
            (``OUTLIER_MIN_DISTRICT_LISTINGS``).

    Returns:
        District → benchmark, sorted by district; districts with fewer
        than ``min_listings`` usable listings are left out.
    """
    by_district: dict[str, list[float]] = {}
    for point in points:
        if point.is_price_outlier or not point.district or point.price_per_sqm <= 0:
            continue
        by_district.setdefault(point.district, []).append(float(point.price_per_sqm))
    return {
        district: DistrictBenchmark(
            median_price_per_sqm=round(statistics.median(sorted(values)), 2),
            listing_count=len(values),
        )
        for district, values in sorted(by_district.items())
        if len(values) >= min_listings
    }


def value_listing(
    point: PricePoint, benchmarks: dict[str, DistrictBenchmark], min_discount_pct: float
) -> Valuation:
    """Score one listing against its district benchmark.

    Args:
        point: The listing's price point.
        benchmarks: Output of :func:`district_benchmarks`.
        min_discount_pct: ``UNDERVALUED_DISCOUNT`` (percent).

    Returns:
        The listing's valuation. An outlier is never undervalued.
    """
    benchmark = benchmarks.get(point.district)
    if benchmark is None:
        return Valuation(benchmark=None, discount_pct=None, is_undervalued=False)
    discount = compute_undervalue_discount(point.price_per_sqm, benchmark.median_price_per_sqm)
    undervalued = discount >= min_discount_pct and not point.is_price_outlier
    return Valuation(benchmark=benchmark, discount_pct=discount, is_undervalued=undervalued)


def undervalued_ids(
    points: Iterable[PricePoint], benchmarks: dict[str, DistrictBenchmark], min_discount_pct: float
) -> list[str]:
    """Undervalued listing ids, largest discount first (ties by id).

    Args:
        points: Listings to check (e.g. the current run's).
        benchmarks: Output of :func:`district_benchmarks`.
        min_discount_pct: ``UNDERVALUED_DISCOUNT`` (percent).

    Returns:
        Listing ids, deterministic order.
    """
    scored = [(point, value_listing(point, benchmarks, min_discount_pct)) for point in points]
    chosen = [(point.listing_id, value.discount_pct or 0.0) for point, value in scored if value.is_undervalued]
    return [listing_id for listing_id, _ in sorted(chosen, key=lambda item: (-item[1], item[0]))]
