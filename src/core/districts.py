"""Canonical Riyadh districts and their aliases (single source of truth).

Pure deterministic Python, no I/O. Used by sourcing (per-district queries
and caps), cleaning (location → district) and the runs API (request
validation).
"""

from __future__ import annotations

import re
from functools import lru_cache

# Canonical name → aliases (English spellings/transliterations and Arabic).
CANONICAL_DISTRICTS: dict[str, tuple[str, ...]] = {
    "Olaya": ("Olaya", "Al Olaya", "Al-Olaya", "Olaia", "العليا", "عليا"),
    "Al_Malqa": ("Al Malqa", "Al-Malqa", "Malqa", "Al Malga", "الملقا", "ملقا"),
    "Al_Nakheel": ("Al Nakheel", "Al-Nakheel", "An Nakheel", "An-Nakheel", "Nakheel", "Al Nakhil", "النخيل", "نخيل"),
    "Al_Rawdah": ("Al Rawdah", "Al-Rawdah", "Ar Rawdah", "Ar-Rawdah", "Rawdah", "Al Rawda", "الروضة", "روضة"),
    "KAFD": ("KAFD", "King Abdullah Financial District", "King Abdullah Financial", "كافد", "مركز الملك عبدالله المالي"),
    "Al_Naseem": ("Al Naseem", "Al-Naseem", "An Naseem", "An-Naseem", "Naseem", "Al Nasim", "النسيم", "نسيم"),
    "Al_Shifa": ("Al Shifa", "Al-Shifa", "Ash Shifa", "Ash-Shifa", "Shifa", "الشفا", "شفا"),
    "Al_Wurud": ("Al Wurud", "Al-Wurud", "Al Worood", "Al Wurood", "Al Woroud", "Wurud", "الورود", "الوروود", "ورود"),
}

# Districts searched when /analyze is called without districts (legacy default).
ANALYZE_FALLBACK_DISTRICTS: list[str] = ["Olaya", "Al_Malqa", "Al_Nakheel", "Al_Rawdah", "KAFD", "Al_Naseem"]

_ARABIC_DIACRITICS = re.compile(r"[ً-ٰٟـ]")  # harakat + tatweel
_SEPARATORS = re.compile(r"[_\-–—/|,،.()]+")
_WORD_CHAR = r"0-9a-z؀-ۿ"


def _normalise(text: str) -> str:
    """Lower-case, strip Arabic diacritics, turn separators into spaces.

    Args:
        text: Raw location text in any language.

    Returns:
        Text with single spaces between words.
    """
    text = _ARABIC_DIACRITICS.sub("", text.lower())
    text = text.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا")
    return " ".join(_SEPARATORS.sub(" ", text).split())


@lru_cache(maxsize=1)
def _alias_patterns() -> list[tuple[re.Pattern[str], str]]:
    """Whole-word patterns for every alias, longest first (most specific wins).

    Returns:
        (compiled pattern, canonical district) pairs.
    """
    pairs = [
        (_normalise(alias), canonical)
        for canonical, aliases in CANONICAL_DISTRICTS.items()
        for alias in (canonical, *aliases)
    ]
    pairs.sort(key=lambda pair: len(pair[0]), reverse=True)
    return [
        (re.compile(rf"(?<![{_WORD_CHAR}]){re.escape(alias)}(?![{_WORD_CHAR}])"), canonical)
        for alias, canonical in pairs
    ]


def canonical_district(raw_location: str | None) -> str | None:
    """Map any location string to its canonical district, if it names one.

    Matches aliases as whole words, so "Al Nakheel, North Riyadh",
    "Al_Malqa" and "حي النخيل" all resolve, while "Nakheelwood" does not.

    Args:
        raw_location: Location, title or district text.

    Returns:
        Canonical district name (e.g. "Al_Nakheel"), or None.
    """
    if not raw_location:
        return None
    text = _normalise(raw_location)
    for pattern, canonical in _alias_patterns():
        if pattern.search(text):
            return canonical
    return None


def mentioned_districts(text: str) -> set[str]:
    """Every canonical district a text names (whole-word alias matches).

    Args:
        text: Free text, e.g. an LLM commentary.

    Returns:
        Canonical district names found.
    """
    normalised = _normalise(text)
    return {canonical for pattern, canonical in _alias_patterns() if pattern.search(normalised)}


def display_name(district: str) -> str:
    """Human-readable name of a district, as used in search queries and reports.

    Canonical ids use underscores ("Al_Malqa"); people and search engines
    use spaces ("Al Malqa"). The display name is the first alias.

    Args:
        district: Canonical district id (or any other name, passed through
            with underscores replaced by spaces).

    Returns:
        The display name, e.g. "Al Malqa" for "Al_Malqa", "KAFD" for "KAFD".
    """
    aliases = CANONICAL_DISTRICTS.get(district)
    return aliases[0] if aliases else district.replace("_", " ")
