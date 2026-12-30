"""Canonical district mapping with messy, bilingual inputs."""

from __future__ import annotations

import pytest

from src.core.districts import (
    ANALYZE_FALLBACK_DISTRICTS,
    CANONICAL_DISTRICTS,
    canonical_district,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Al Nakheel, North Riyadh", "Al_Nakheel"),
        ("Al_Malqa", "Al_Malqa"),
        ("al-malqa", "Al_Malqa"),
        ("An Nakheel", "Al_Nakheel"),
        ("AL NAKHEEL", "Al_Nakheel"),
        ("Villa in Olaya, Riyadh", "Olaya"),
        ("Ar Rawdah district", "Al_Rawdah"),
        ("King Abdullah Financial District (KAFD)", "KAFD"),
        ("Ash Shifa / South Riyadh", "Al_Shifa"),
        ("Al Worood", "Al_Wurud"),
        ("العليا", "Olaya"),
        ("حي النخيل، الرياض", "Al_Nakheel"),
        ("حيّ الملقا", "Al_Malqa"),
        ("Olaya", "Olaya"),
    ],
)
def test_messy_locations_map_to_canonical_names(raw: str, expected: str) -> None:
    assert canonical_district(raw) == expected


@pytest.mark.parametrize("raw", [None, "", "Unknown Area", "Nakheelwood", "Jeddah Corniche", "Downtown"])
def test_unmappable_locations_return_none(raw: str | None) -> None:
    assert canonical_district(raw) is None


def test_every_canonical_name_maps_to_itself() -> None:
    assert len(CANONICAL_DISTRICTS) == 8
    for name in CANONICAL_DISTRICTS:
        assert canonical_district(name) == name


def test_analyze_fallback_uses_canonical_names() -> None:
    assert all(canonical_district(name) == name for name in ANALYZE_FALLBACK_DISTRICTS)
