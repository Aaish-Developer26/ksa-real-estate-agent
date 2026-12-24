"""Unit tests for the deterministic normalizer functions."""

from __future__ import annotations

from src.agents.cleaning.normalizer import (
    compute_price_per_sqm,
    extract_rera_number,
    normalize_district,
    normalize_property_type,
    parse_area_sqm,
    parse_price_sar,
)


def test_parse_price_sar_english_format() -> None:
    assert parse_price_sar("1,500,000 SAR") == 1500000.0


def test_parse_price_sar_arabic_numerals() -> None:
    assert parse_price_sar("١٥٠٠٠٠٠ ريال") == 1500000.0


def test_parse_price_sar_millions_suffix() -> None:
    assert parse_price_sar("1.5M SAR") == 1500000.0


def test_parse_price_sar_thousands_suffix() -> None:
    assert parse_price_sar("750K SAR") == 750000.0


def test_parse_price_sar_none_input() -> None:
    assert parse_price_sar(None) is None


def test_parse_price_sar_empty_string() -> None:
    assert parse_price_sar("") is None


def test_parse_area_sqm_arabic_unit() -> None:
    assert parse_area_sqm("250 م²") == 250.0


def test_parse_area_sqm_sqft_conversion() -> None:
    result = parse_area_sqm("2691 sqft")
    assert result is not None
    assert abs(result - 250.07) < 0.1


def test_parse_area_sqm_none_input() -> None:
    assert parse_area_sqm(None) is None


def test_compute_price_per_sqm_valid() -> None:
    assert compute_price_per_sqm(1_000_000.0, 200.0) == 5000.0


def test_compute_price_per_sqm_zero_area() -> None:
    assert compute_price_per_sqm(1_000_000.0, 0.0) is None


def test_compute_price_per_sqm_none_inputs() -> None:
    assert compute_price_per_sqm(None, 200.0) is None


def test_extract_rera_number_valid() -> None:
    assert extract_rera_number("RERA: 1234567890") == "1234567890"


def test_extract_rera_number_none() -> None:
    assert extract_rera_number(None) is None


def test_extract_rera_number_not_found() -> None:
    assert extract_rera_number("No RERA here") is None


def test_normalize_district_arabic() -> None:
    assert normalize_district("العليا") == "Olaya"


def test_normalize_district_case_insensitive() -> None:
    assert normalize_district("olaya") == "Olaya"


def test_normalize_district_substring() -> None:
    assert normalize_district("Villa in Olaya, Riyadh") == "Olaya"


def test_normalize_district_unknown() -> None:
    assert normalize_district("Unknown Area") is None


def test_normalize_property_type_arabic() -> None:
    assert normalize_property_type("فيلا") == "villa"


def test_normalize_property_type_unknown() -> None:
    assert normalize_property_type("unknown type") == "other"
