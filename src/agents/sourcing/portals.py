"""Which portal a URL belongs to, and whether it points at one listing.

Pure deterministic Python, no I/O. Patterns come from the 6E.3b diagnostic
of real Brave results for Riyadh districts:

    Bayut            /en/property/details-88100288.html
    Aqar             …/al-malqa/apartment-for-sale-6834776   (last segment)
    Property Finder  /en/plp/buy/apartment-for-sale-…-51605080.html
    Wasalt           /en/property/<country>/<slug>-5743435
                     /en/project/<city>/<project>/<unit>-169929

Everything else on those portals (district/type indexes, pagination such
as ``page-2`` or ``/riyadh/170``, "3-bedroom-apartments-…" lists, blogs) is
not a single listing. Other hosts get a conservative generic rule.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal
from urllib.parse import unquote, urlparse

Portal = Literal["bayut", "aqar", "propertyfinder", "wasalt", "other"]

KNOWN_PORTALS: tuple[Portal, ...] = ("bayut", "propertyfinder", "aqar", "wasalt")

# Host (without "www.") → portal. Only real portal domains.
_HOSTS: dict[str, Portal] = {
    "bayut.sa": "bayut",
    "sa.aqar.fm": "aqar",
    "propertyfinder.sa": "propertyfinder",
    "wasalt.sa": "wasalt",
}

# Domain used in ``site:`` search queries for each portal.
SITE_DOMAINS: dict[Portal, str] = {
    "bayut": "bayut.sa",
    "propertyfinder": "propertyfinder.sa",
    "aqar": "sa.aqar.fm",
    "wasalt": "wasalt.sa",
}

_ID_PREFIX: dict[Portal, str] = {"bayut": "BAYUT", "aqar": "AQAR", "propertyfinder": "PF", "wasalt": "WASALT"}

_LANG = r"(?:/(?:en|ar))?"
_LISTING_PATTERNS: dict[Portal, tuple[re.Pattern[str], ...]] = {
    "bayut": (re.compile(rf"^{_LANG}/property/details-(\d{{4,}})\.html$"),),
    "aqar": (
        # English slug: …/apartment-for-sale-6834776 ; Arabic: …/شقة-للبيع-6834776
        re.compile(r"/[^/]*(?:for-(?:sale|rent)|للبيع|للإيجار|للايجار)-(\d{5,})/?$"),
        # Arabic paths that end in a bare id: /فلل-للبيع/الرياض/6182933
        re.compile(r"/(\d{6,})/?$"),
    ),
    "propertyfinder": (
        re.compile(rf"^{_LANG}/plp/(?:buy|rent|commercial-buy|commercial-rent)/[^/]+-(\d{{4,}})\.html$"),
    ),
    "wasalt": (
        re.compile(rf"^{_LANG}/property/[^/]+/[^/]+-(\d{{5,}})/?$"),
        re.compile(rf"^{_LANG}/project/[^/]+/[^/]+/[^/]+-(\d{{5,}})/?$"),
    ),
}

# Generic rule for other hosts (incl. the demo dataset's aqar.sa URLs).
_NON_LISTING_SEGMENTS = frozenset({
    "search", "results", "news", "blog", "blogs", "article", "articles", "category",
    "categories", "tag", "tags", "help", "about", "contact", "login", "signup", "guides",
    "area-guides", "areas",
})
_LISTING_KEYWORDS = frozenset({"listing", "listings", "ad", "ads", "ad-details", "property", "properties", "details"})
_PAGINATION = re.compile(r"^(?:page-?\d+|p\d+|\d{1,3})$")
# A slug ending in an id ("villa-al-malqa-12345"); a bare number ("/project/13537") is not enough.
_TRAILING_ID = re.compile(r"[a-z\u0600-\u06ff][-_](\d{4,})(?:\.html?)?$")
_SEARCH_QUERY_KEYS = ("q=", "query=", "search=", "keyword=")


@dataclass(frozen=True)
class PortalUrl:
    """Classification of one URL.

    Attributes:
        portal: Known portal, or "other".
        is_single_listing: True if the URL points at exactly one listing.
        listing_id: Stable id such as "BAYUT-88100288" (None if not a listing).
    """

    portal: Portal
    is_single_listing: bool
    listing_id: str | None = None


def portal_of(host: str | None) -> Portal:
    """Portal for a host name ("www.bayut.sa" → "bayut").

    Args:
        host: URL host, any case, with or without "www.".

    Returns:
        The portal, or "other".
    """
    return _HOSTS.get((host or "").lower().removeprefix("www."), "other")


def _classify_known(portal: Portal, path: str) -> PortalUrl:
    for pattern in _LISTING_PATTERNS[portal]:
        match = pattern.search(path)
        if match:
            return PortalUrl(portal, True, f"{_ID_PREFIX[portal]}-{match.group(1)}")
    return PortalUrl(portal, False)


def _classify_other(host: str, path: str, query: str) -> PortalUrl:
    segments = [segment.lower() for segment in path.split("/") if segment]
    if not segments or any(segment in _NON_LISTING_SEGMENTS for segment in segments):
        return PortalUrl("other", False)
    if any(key in query.lower() for key in _SEARCH_QUERY_KEYS):
        return PortalUrl("other", False)
    site = host.removeprefix("www.").split(".")[0].upper() or "WEB"
    # "/listing/<id>", "/ad-details/596630", "/properties/26918" — checked before
    # pagination so short demo ids ("/listing/1") still count.
    for keyword, value in zip(segments, segments[1:]):
        if keyword in _LISTING_KEYWORDS and any(char.isdigit() for char in value) and not value.startswith("page"):
            return PortalUrl("other", True, f"{site}-{value.rsplit('.', 1)[0].upper()}")
    if _PAGINATION.match(segments[-1]):
        return PortalUrl("other", False)
    match = _TRAILING_ID.search(segments[-1])
    if match:
        return PortalUrl("other", True, f"{site}-{match.group(1)}")
    return PortalUrl("other", False)


def classify(url: str | None) -> PortalUrl:
    """Classify a URL: portal, single listing or not, and its listing id.

    Args:
        url: Absolute http(s) URL.

    Returns:
        The classification; malformed URLs are "other" and not listings.
    """
    parsed = urlparse((url or "").strip())
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return PortalUrl("other", False)
    path = unquote(parsed.path)
    portal = portal_of(parsed.hostname)
    if portal == "other":
        return _classify_other(parsed.hostname or "", path, parsed.query)
    return _classify_known(portal, path)


PORTAL_LABELS: dict[Portal, str] = {
    "bayut": "Bayut",
    "aqar": "Aqar",
    "propertyfinder": "Property Finder",
    "wasalt": "Wasalt",
    "other": "Other site",
}


def display_listing_id(listing_id: str) -> str:
    """Short listing id for report text — portal + id, never a full URL.

    Live listings already have ids such as "BAYUT-88100288". Older rows used
    the URL itself as the id; those are classified to recover the portal id,
    or shown as "<host> page" when the URL is not a single listing.

    Args:
        listing_id: The stored listing id.

    Returns:
        A short id such as "BAYUT-88100288" or "propertyfinder.sa page".
    """
    if not listing_id.lower().startswith(("http://", "https://")):
        return listing_id
    parsed = classify(listing_id)
    if parsed.listing_id:
        return parsed.listing_id
    host = (urlparse(listing_id).hostname or "unknown site").removeprefix("www.")
    return f"{host} page"


def portal_label(portal: str) -> str:
    """Display name of a portal ("propertyfinder" → "Property Finder").

    Args:
        portal: Portal key as stored on a listing.

    Returns:
        The label, or the key itself for an unknown portal.
    """
    for key, label in PORTAL_LABELS.items():
        if key == portal:
            return label
    return portal
