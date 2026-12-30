"""Deterministic price / area / district / type extraction from search results.

Pure Python, no LLM, no I/O. Works on a search result's title and snippet
only (listing pages are never fetched). Per-portal source rules, from the
6E.3b diagnostic:

    Bayut     price from the title ("… at 3,800,000 - 28 Photos …"), area
              from the snippet ("340 sqm"); title, then snippet otherwise.
    Aqar      TITLE ONLY — Aqar snippets mix in neighbouring listings.
    others    title first, then snippet.

"sqft" values are not trusted (Bayut shows "Studio, 109 sqft" for 109 m²
units): a listing whose only area is in sqft gets no area and the issue
"sqft_suspect".

District matching needs Riyadh context, so a same-named district elsewhere
("Al Nakhil, Rumah") is never taken for a Riyadh one:

    Bayut     the title's "in <district>, <area> at …" location decides: the
              area must name Riyadh ("North Riyadh"), and the district comes
              from that location only (never from other districts the
              snippet happens to mention).
    others    the title, snippet or URL must mention Riyadh (الرياض).

A listing without Riyadh context gets no district and the issue
"not_riyadh". An advertisement licence number shown after "license" /
"ترخيص" is kept as text (never verified).
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from typing import Literal

from src.agents.sourcing.portals import Portal
from src.core.districts import canonical_district

ValueSource = Literal["title", "snippet"]
AreaIssue = Literal["sqft_suspect"]
PlaceIssue = Literal["not_riyadh"]

# Arabic-Indic and Extended (Persian) digits, Arabic thousands/decimal separators.
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٬٫", "01234567890123456789,.")
_TAGS = re.compile(r"<[^>]+>")
_NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
_CURRENCY = r"SAR|SR|ريال|ر\.س|﷼|\u20c1"
_SCALE = r"million|mn|مليون"
_NOT_PER_AREA = r"(?!\s*/\s*(?:sqm|m²|m2|متر|م²))"  # "16,112 SAR/sqm" is a rate, not a price

_PRICE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(rf"(?:{_CURRENCY})\s*({_NUM})\s*({_SCALE})?{_NOT_PER_AREA}", re.I),
    re.compile(rf"({_NUM})\s*({_SCALE})?\s*(?:{_CURRENCY}){_NOT_PER_AREA}", re.I),
    re.compile(rf"({_NUM})\s*({_SCALE})\b", re.I),  # "Sale at 63 million"
)
_BAYUT_TITLE_PRICE = re.compile(rf"\bat\s+({_NUM})\s+-\s", re.I)
_AREA = re.compile(
    rf"({_NUM})\s*(?:m²|m2\b|sqm\b|sq\.?\s?m(?:eters?|etres?)?\b|square\s+met(?:er|re)s?\b|متر\s*مربع|متر|م²|م2)",
    re.I,
)
_RIYADH = re.compile(r"(?<![a-z])riyadh|الرياض", re.I)
_BAYUT_LOCATION = re.compile(r"\bin\s+(?P<district>[^,|]+?),\s*(?P<area>[^,|]+?)\s+at\s+\d", re.I)
_LICENCE = re.compile(
    r"(?:licen[cs]e|ترخيص)(?:\s+(?:الإعلان|الاعلان|الإعلاني|الاعلاني))?"
    r"\s*(?:no\.?|number|#|رقم)?\s*[:：#]?\s*(\d{5,15})",
    re.I,
)
_SQFT = re.compile(rf"({_NUM})\s*(?:sq\.?\s?ft\b|sqft\b|square\s+f(?:ee|oo)t\b)", re.I)

MIN_PRICE_SAR, MAX_PRICE_SAR = 10_000.0, 5_000_000_000.0
MIN_AREA_SQM, MAX_AREA_SQM = 5.0, 1_000_000.0

_PROPERTY_TYPES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("villa", ("villa", "فيلا", "فلة", "فلل")),
    ("apartment", ("apartment", "flat", "studio", "شقة", "شقق", "شقه")),
    ("land", ("land", "plot", "أرض", "ارض", "أراضي")),
    ("floor", ("floor", "دور")),
    ("building", ("building", "عمارة", "عمائر", "مبنى")),
    ("compound", ("compound", "مجمع")),
    ("commercial", ("commercial", "office", "showroom", "store", "shop", "تجاري", "مكتب", "محل")),
)


@dataclass(frozen=True)
class ExtractedFields:
    """Values extracted from one search result, with where each came from.

    Attributes:
        price_sar: Price in SAR, or None.
        price_source: "title" or "snippet" (None without a price).
        area_sqm: Area in m², or None.
        area_source: "title" or "snippet" (None without an area).
        area_issue: "sqft_suspect" when only a sqft area was found.
        district: Canonical district, or None.
        property_type: Coarse type keyword ("villa", "apartment", …), or None.
        place_issue: "not_riyadh" when the result has no Riyadh context.
        ad_licence_number: Licence number shown in the text, or None.
    """

    price_sar: float | None
    price_source: ValueSource | None
    area_sqm: float | None
    area_source: ValueSource | None
    area_issue: AreaIssue | None
    district: str | None
    property_type: str | None
    place_issue: PlaceIssue | None = None
    ad_licence_number: str | None = None


def clean_text(text: str | None) -> str:
    """Strip HTML tags/entities from a snippet and normalise Arabic digits.

    Args:
        text: Raw title or snippet (Brave wraps matches in <strong>).

    Returns:
        Plain text with ASCII digits.
    """
    return " ".join(html.unescape(_TAGS.sub("", text or "")).translate(_DIGITS).split())


def _number(raw: str) -> float:
    return float(raw.replace(",", ""))


def parse_price(text: str) -> float | None:
    """First plausible SAR price in ``text``.

    Args:
        text: Cleaned text (see ``clean_text``).

    Returns:
        Price in SAR within the sanity range, or None.
    """
    for pattern in _PRICE_PATTERNS:
        for match in pattern.finditer(text):
            value = _number(match.group(1)) * (1_000_000.0 if match.group(2) else 1.0)
            if MIN_PRICE_SAR <= value <= MAX_PRICE_SAR:
                return value
    return None


def parse_bayut_title_price(title: str) -> float | None:
    """Bayut titles carry the price without a currency: "… at 3,800,000 - 28 Photos".

    Args:
        title: Cleaned Bayut title.

    Returns:
        Price in SAR, or None.
    """
    match = _BAYUT_TITLE_PRICE.search(title)
    value = _number(match.group(1)) if match else None
    return value if value is not None and MIN_PRICE_SAR <= value <= MAX_PRICE_SAR else None


def parse_area(text: str) -> float | None:
    """First plausible area in square metres in ``text`` (sqft is ignored).

    Args:
        text: Cleaned text.

    Returns:
        Area in m² within the sanity range, or None.
    """
    for match in _AREA.finditer(text):
        value = _number(match.group(1))
        if MIN_AREA_SQM <= value <= MAX_AREA_SQM:
            return value
    return None


def has_sqft_area(text: str) -> bool:
    """True if ``text`` states an area in square feet.

    Args:
        text: Cleaned text.

    Returns:
        Whether a sqft area is present.
    """
    return bool(_SQFT.search(text))


def infer_property_type(*texts: str) -> str | None:
    """Coarse property type from keywords (English or Arabic), first text first.

    Args:
        *texts: Title, URL path, snippet — in priority order.

    Returns:
        A type keyword, or None.
    """
    for text in texts:
        lowered = text.lower()
        for label, keywords in _PROPERTY_TYPES:
            if any(re.search(rf"(?<![a-z]){re.escape(keyword)}", lowered) for keyword in keywords):
                return label
    return None


def parse_ad_licence(*texts: str) -> str | None:
    """Advertisement licence number shown after "license" / "ترخيص", as text.

    Args:
        texts: Cleaned title / snippet texts.

    Returns:
        The digits of the first licence number found, or None. Never verified.
    """
    for text in texts:
        match = _LICENCE.search(text)
        if match:
            return match.group(1)
    return None


def has_riyadh_context(*texts: str) -> bool:
    """Does any text (title, snippet, URL path) mention Riyadh?

    Args:
        texts: Texts to check.

    Returns:
        True if "Riyadh" or "الرياض" appears.
    """
    return any(_RIYADH.search(text) for text in texts)


def resolve_district(
    portal: Portal, title: str, snippet: str, url_path: str
) -> tuple[str | None, PlaceIssue | None]:
    """Canonical Riyadh district of a result, or why it has none.

    Args:
        portal: Portal of the result URL.
        title: Cleaned title.
        snippet: Cleaned snippet.
        url_path: Decoded URL path.

    Returns:
        (district or None, "not_riyadh" or None).
    """
    if portal == "bayut":
        location = _BAYUT_LOCATION.search(title)
        if location:
            if not has_riyadh_context(location["area"]):
                return None, "not_riyadh"
            return canonical_district(location["district"]), None
    if not has_riyadh_context(title, snippet, url_path):
        return None, "not_riyadh"
    path_words = url_path.replace("/", " ").replace("-", " ")
    texts = [title] if portal == "aqar" else [title, snippet]
    return next((d for d in (canonical_district(text) for text in [*texts, path_words]) if d), None), None


def _sources(portal: Portal, title: str, snippet: str) -> list[tuple[ValueSource, str]]:
    if portal == "aqar":
        return [("title", title)]
    return [("title", title), ("snippet", snippet)]


def _price(portal: Portal, sources: list[tuple[ValueSource, str]]) -> tuple[float | None, ValueSource | None]:
    if portal == "bayut":
        value = parse_bayut_title_price(sources[0][1])
        if value is not None:
            return value, "title"
    for source, text in sources:
        value = parse_price(text)
        if value is not None:
            return value, source
    return None, None


def _area(portal: Portal, sources: list[tuple[ValueSource, str]]) -> tuple[float | None, ValueSource | None, AreaIssue | None]:
    ordered = list(reversed(sources)) if portal == "bayut" else sources  # Bayut: snippet first
    for source, text in ordered:
        value = parse_area(text)
        if value is not None:
            return value, source, None
    if any(has_sqft_area(text) for _, text in sources):
        return None, None, "sqft_suspect"
    return None, None, None


def extract_fields(portal: Portal, title: str | None, snippet: str | None, url_path: str = "") -> ExtractedFields:
    """Extract price, area, district and type from one search result.

    Args:
        portal: Portal of the result URL.
        title: Result title.
        snippet: Result snippet (description).
        url_path: Decoded URL path, used for district/type when the text has none.

    Returns:
        The extracted fields with their sources.
    """
    clean_title, clean_snippet = clean_text(title), clean_text(snippet)
    sources = _sources(portal, clean_title, clean_snippet)
    price, price_source = _price(portal, sources)
    area, area_source, area_issue = _area(portal, sources)
    path_words = url_path.replace("/", " ").replace("-", " ")
    district, place_issue = resolve_district(portal, clean_title, clean_snippet, url_path)
    return ExtractedFields(
        price_sar=price,
        price_source=price_source,
        area_sqm=area,
        area_source=area_source,
        area_issue=area_issue,
        district=district,
        property_type=infer_property_type(clean_title, path_words, clean_snippet),
        place_issue=place_issue,
        ad_licence_number=parse_ad_licence(clean_title, clean_snippet),
    )
