"""Phase 6E.3c data sanity: hard plausibility drops and robust outlier flags."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from pydantic import ValidationError

from src.agents.analyst.agent import (
    _compute_benchmarks_from_state,
    _validate_listing_ids,
    usable_benchmarks,
)
from src.agents.cleaning.agent import cleaning_node, sanity_limits
from src.agents.cleaning.outliers import mark_price_outliers
from src.agents.cleaning.triage import (
    SanityLimits,
    build_funnel,
    plausibility_check,
    precheck,
)
from src.core.config import Settings
from src.core.state import AgentState, CleanedListing, RawListing
from src.tools.quant_tools import robust_z_scores

LIMITS = SanityLimits(min_area_sqm=20, max_area_sqm=50_000, min_price_per_sqm=500, max_price_per_sqm=60_000)


# ── Hard plausibility rules ───────────────────────────────────────────


@pytest.mark.parametrize(
    ("area", "ppsqm", "expected"),
    [
        (20.0, 5_000.0, None),  # area exactly at the minimum passes
        (19.99, 5_000.0, "implausible_area"),
        (50_000.0, 5_000.0, None),  # area exactly at the maximum passes
        (50_000.01, 5_000.0, "implausible_area"),
        (200.0, 500.0, None),  # price/m² exactly at the minimum passes
        (200.0, 499.99, "implausible_price_per_sqm"),
        (200.0, 60_000.0, None),  # price/m² exactly at the maximum passes
        (200.0, 60_000.01, "implausible_price_per_sqm"),
        (7.0, 33.0, "implausible_area"),  # area is checked first
    ],
)
def test_plausibility_boundaries(area: float, ppsqm: float, expected: str | None) -> None:
    assert plausibility_check(area, ppsqm, LIMITS) == expected


def test_precheck_drops_a_yearly_rent_read_as_a_sale_price() -> None:
    # The real legacy row: SAR 25,000 for 750 m² = 33 SAR/m².
    entry = {"source_url": None, "price_sar": 25_000.0, "area_sqm": 750.0}
    assert precheck(entry, LIMITS) == "implausible_price_per_sqm"


def test_precheck_keeps_missing_checks_before_plausibility() -> None:
    assert precheck({"price_sar": None, "area_sqm": 1.0}, LIMITS) == "missing_price"
    assert precheck({"price_sar": 1_000_000.0, "area_sqm": 0}, LIMITS) == "missing_area"
    assert precheck({"price_sar": 1_000_000.0, "area_sqm": 200.0}, LIMITS) is None


def test_precheck_without_limits_uses_documented_defaults() -> None:
    assert SanityLimits() == LIMITS
    assert precheck({"price_sar": 10_000_000.0, "area_sqm": 100.0}) == "implausible_price_per_sqm"


SANITY_VARS = [
    "MIN_AREA_SQM", "MAX_AREA_SQM", "MIN_PRICE_PER_SQM", "MAX_PRICE_PER_SQM",
    "OUTLIER_MIN_DISTRICT_LISTINGS", "OUTLIER_ROBUST_Z", "LITELLM_MODEL",
]


def test_settings_defaults_and_inconsistent_ranges(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)  # no .env file
    for name in SANITY_VARS:
        monkeypatch.delenv(name, raising=False)
    base: dict[str, Any] = {
        "postgres_url": "postgresql://u:p@db/x", "postgres_user": "u", "postgres_password": "p",
        "postgres_db": "x", "litellm_model": "groq/llama", "groq_api_key": "k",
    }
    settings = Settings(**base, _env_file=None)  # type: ignore[call-arg]
    assert sanity_limits(settings) == LIMITS
    assert (settings.outlier_min_district_listings, settings.outlier_robust_z) == (5, 3.5)
    with pytest.raises(ValidationError, match="MIN_AREA_SQM"):
        Settings(**base, min_area_sqm=100, max_area_sqm=100, _env_file=None)  # type: ignore[call-arg]
    with pytest.raises(ValidationError, match="MIN_PRICE_PER_SQM"):
        Settings(**base, min_price_per_sqm=70_000, _env_file=None)  # type: ignore[call-arg]


def test_default_model_is_gpt_6_luna(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("LITELLM_MODEL", raising=False)
    settings = Settings(  # type: ignore[call-arg]
        postgres_url="postgresql://u:p@db/x", postgres_user="u", postgres_password="p", postgres_db="x",
        openai_api_key="k", _env_file=None,
    )
    assert settings.litellm_model == "openai/gpt-6-luna"


def test_funnel_counts_new_reasons_and_flagged_outliers() -> None:
    funnel = build_funnel(5, 2, Counter({"implausible_area": 1, "implausible_price_per_sqm": 2}), 1)
    assert funnel["dropped"] == 3
    assert funnel["dropped_by_reason"]["implausible_area"] == 1
    assert funnel["dropped_by_reason"]["implausible_price_per_sqm"] == 2
    assert funnel["flagged_outliers"] == 1


# ── Robust z-scores ───────────────────────────────────────────────────


def test_robust_z_scores_use_median_and_mad() -> None:
    # median 10, |dev| = 2,1,0,1,2 → MAD 1; z = 0.6745 * dev / 1
    assert robust_z_scores([8, 9, 10, 11, 12]) == pytest.approx([-1.349, -0.6745, 0.0, 0.6745, 1.349], abs=1e-3)


def test_robust_z_scores_fall_back_to_mean_absolute_deviation_when_mad_is_zero() -> None:
    # MAD 0 (three equal values); meanAD = 50/5 = 10 → z = 50 / (1.253314 * 10)
    scores = robust_z_scores([100, 100, 100, 100, 150])
    assert scores[:4] == [0.0] * 4 and scores[4] == pytest.approx(3.989, abs=1e-3)


def test_robust_z_scores_identical_or_empty() -> None:
    assert robust_z_scores([5, 5, 5]) == [0.0, 0.0, 0.0]
    assert robust_z_scores([]) == []


# ── Outlier flags ─────────────────────────────────────────────────────


def cleaned(listing_id: str, ppsqm: float, district: str = "Olaya", **extra: Any) -> CleanedListing:
    return CleanedListing(
        listing_id=listing_id, price_sar=ppsqm * 100, area_sqm=100.0, price_per_sqm=ppsqm,
        district=district, property_type="villa", **extra,
    )


DISTRICT = [cleaned(f"L{i}", value) for i, value in enumerate([10_000, 10_500, 11_000, 11_500, 31_000])]


def test_outlier_flagged_with_reason_when_district_has_enough_listings() -> None:
    marked = mark_price_outliers(DISTRICT, min_listings=5, threshold=3.5)
    flagged = [listing for listing in marked if listing.is_price_outlier]
    assert [listing.listing_id for listing in flagged] == ["L4"]
    reason = flagged[0].outlier_reason or ""
    assert "31,000 SAR is far above the Olaya median of 11,000 SAR/m²" in reason and "5 listings" in reason
    assert [listing.listing_id for listing in marked] == [listing.listing_id for listing in DISTRICT]


def test_no_outlier_judgement_below_minimum_district_listings() -> None:
    assert not any(listing.is_price_outlier for listing in mark_price_outliers(DISTRICT[1:], 5, 3.5))
    assert not any(listing.is_price_outlier for listing in mark_price_outliers(DISTRICT, 6, 3.5))


def test_low_outliers_are_flagged_too() -> None:
    listings = [cleaned(f"L{i}", value) for i, value in enumerate([10_000, 10_500, 11_000, 11_500, 1_200])]
    marked = mark_price_outliers(listings, 5, 3.5)
    assert marked[4].is_price_outlier and "below" in (marked[4].outlier_reason or "")


def test_score_equal_to_threshold_is_not_flagged() -> None:
    # Last value's robust z is exactly 3.0 → flagged above 2.999, not at 3.0.
    values = [8, 9, 10, 11, 10 + 3.0 / 0.6745]
    z = robust_z_scores(values)[-1]
    listings = [cleaned(f"L{i}", value * 1_000) for i, value in enumerate(values)]
    assert not mark_price_outliers(listings, 5, z)[-1].is_price_outlier
    assert mark_price_outliers(listings, 5, z - 0.001)[-1].is_price_outlier


def test_districts_are_judged_separately() -> None:
    other = [cleaned(f"M{i}", 31_000 + i * 100, district="Al_Malqa") for i in range(4)]
    marked = mark_price_outliers([*DISTRICT, *other], 5, 3.5)
    assert [listing.listing_id for listing in marked if listing.is_price_outlier] == ["L4"]


# ── Outliers are never undervalued opportunities ──────────────────────


def test_validated_ids_exclude_flagged_outliers() -> None:
    listings = [cleaned("A", 5_000), cleaned("B", 4_000, is_price_outlier=True, outlier_reason="x")]
    assert _validate_listing_ids(["A", "B", "GHOST"], listings) == ["A"]


def test_deterministic_fallback_skips_outliers_and_thin_districts() -> None:
    listings = [
        *(cleaned(f"L{i}", 10_000) for i in range(4)),
        cleaned("CHEAP", 1_000, is_price_outlier=True, outlier_reason="x"),
        cleaned("THIN", 1_000, district="Al_Malqa"),
    ]
    result = _compute_benchmarks_from_state(listings)
    assert result["undervalued_listing_ids"] == []
    assert result["district_analysis"]["Al_Malqa"]["data_quality"] == "insufficient_data"
    assert usable_benchmarks(result["district_analysis"]) == {"Olaya": pytest.approx(8_200.0)}


def test_usable_benchmarks_drop_zero_missing_and_insufficient() -> None:
    analysis = {
        "Olaya": {"avg_price_per_sqm": 9_000, "data_quality": "sufficient"},
        "Al_Malqa": {"avg_price_per_sqm": 15_200, "data_quality": "insufficient_data"},
        "KAFD": {"avg_price_per_sqm": 0},
        "Hittin": {"listing_count": 3},
        "Bad": "n/a",
    }
    assert usable_benchmarks(analysis) == {"Olaya": 9_000.0}


# ── Cleaning node end to end ──────────────────────────────────────────


def raw(listing_id: str, price: str, area: str, location: str = "Olaya") -> RawListing:
    return RawListing(
        listing_id=listing_id, source_url=f"https://www.bayut.sa/en/property/details-{listing_id}.html",
        raw_price=price, raw_area=area, raw_location=location, raw_property_type="villa",
        portal="bayut", price_source="title", area_source="snippet",
    )


async def test_cleaning_node_drops_implausible_and_flags_outliers() -> None:
    listings = [
        raw("1000001", "1,000,000 SAR", "100 m²"),
        raw("1000002", "1,050,000 SAR", "100 m²"),
        raw("1000003", "1,100,000 SAR", "100 m²"),
        raw("1000004", "1,150,000 SAR", "100 m²"),
        raw("1000005", "3,100,000 SAR", "100 m²"),  # outlier: 31,000 SAR/m²
        raw("1000006", "25,000 SAR", "750 m²"),  # 33 SAR/m²: a rent
        raw("1000007", "900,000 SAR", "7 m²"),  # 7 m²
    ]
    state = AgentState(run_id="r", districts=["Olaya"], raw_listings=listings)
    with patch("src.agents.cleaning.agent._semantic_pass", AsyncMock(return_value={})) as semantic:
        result = await cleaning_node(state)
    assert [item.listing_id for item in semantic.call_args.args[0]] == [f"100000{i}" for i in range(1, 6)]
    funnel = result["data_funnel"]
    assert funnel["valid"] == 5 and funnel["flagged_outliers"] == 1
    assert funnel["dropped_by_reason"]["implausible_price_per_sqm"] == 1
    assert funnel["dropped_by_reason"]["implausible_area"] == 1
    kept = {item.listing_id: item for item in result["cleaned_listings"]}
    assert kept["1000005"].is_price_outlier and not kept["1000001"].is_price_outlier
    assert (kept["1000001"].portal, kept["1000001"].price_source, kept["1000001"].area_source) == (
        "bayut", "title", "snippet",
    )
