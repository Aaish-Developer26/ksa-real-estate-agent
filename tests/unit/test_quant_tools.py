"""Unit tests for deterministic quantitative analysis tools."""

from __future__ import annotations

from src.tools.quant_tools import (
    compute_district_statistics,
    compute_undervalue_discount,
    detect_price_outliers,
    rank_investment_opportunities,
)


def test_compute_district_statistics_valid() -> None:
    values = [10000.0, 12000.0, 11000.0, 9000.0, 13000.0]
    result = compute_district_statistics(values)
    assert "mean" in result
    assert "std_dev" in result
    assert abs(result["mean"] - 11000.0) < 0.1


def test_compute_district_statistics_insufficient() -> None:
    result = compute_district_statistics([10000.0])
    assert result == {}


def test_detect_price_outliers_identifies_outlier() -> None:
    """With only 5 values, the extreme outlier's own weight on mean/std

    caps its z-score around ~2.0, so a lower-than-default threshold is
    used here to demonstrate detection on this small sample; the
    production default of 3.0 (the standard 3-sigma rule) is unaffected.
    """
    values = [10000.0, 10200.0, 9800.0, 10100.0, 50000.0]
    ids = ["L1", "L2", "L3", "L4", "L5"]
    outliers = detect_price_outliers(values, ids, z_score_threshold=1.5)
    assert "L5" in outliers


def test_detect_price_outliers_no_outliers() -> None:
    values = [10000.0, 10200.0, 9800.0, 10100.0, 10050.0]
    ids = ["L1", "L2", "L3", "L4", "L5"]
    assert detect_price_outliers(values, ids) == []


def test_compute_undervalue_discount_below_avg() -> None:
    discount = compute_undervalue_discount(8000.0, 10000.0)
    assert discount == 20.0


def test_compute_undervalue_discount_above_avg() -> None:
    discount = compute_undervalue_discount(12000.0, 10000.0)
    assert discount < 0


def test_rank_investment_opportunities_filters_threshold() -> None:
    listings = [
        {"listing_id": "L1", "district": "Olaya", "price_per_sqm": 7000.0, "area_sqm": 300.0},
        {"listing_id": "L2", "district": "Olaya", "price_per_sqm": 9500.0, "area_sqm": 200.0},
    ]
    benchmarks = {"Olaya": 10000.0}
    result = rank_investment_opportunities(listings, benchmarks)
    ids = [r["listing_id"] for r in result]
    assert "L1" in ids
    assert "L2" not in ids
