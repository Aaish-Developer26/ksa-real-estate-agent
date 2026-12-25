"""Statistical price/m² outlier flags for cleaned listings (flag, never drop).

Pure deterministic Python, no I/O, no LLM. A listing is an outlier when its
price/m² is far from its district's median in this run, measured with a
robust z-score (median/MAD, see ``quant_tools.robust_z_scores``). Districts
with too few valid listings are not judged at all.
"""

from __future__ import annotations

import statistics
from collections import defaultdict

from src.core.state import CleanedListing
from src.tools.quant_tools import robust_z_scores


def outlier_reason(price_per_sqm: float, median: float, z_score: float, district: str, count: int) -> str:
    """Human-readable reason, e.g. "price/m² 31,000 SAR is far above the …".

    Args:
        price_per_sqm: The listing's price/m².
        median: Its district's median price/m² in the run.
        z_score: Signed robust z-score.
        district: Canonical district name.
        count: Valid listings in the district.

    Returns:
        The reason text.
    """
    direction = "above" if z_score > 0 else "below"
    return (
        f"price/m² {price_per_sqm:,.0f} SAR is far {direction} the {district.replace('_', ' ')} "
        f"median of {median:,.0f} SAR/m² (robust z {z_score:+.1f}, {count} listings)"
    )


def mark_price_outliers(
    listings: list[CleanedListing], min_listings: int, threshold: float
) -> list[CleanedListing]:
    """Flag listings whose price/m² is a robust outlier within their district.

    A district is judged only when it has at least ``min_listings`` valid
    listings. A listing is flagged when ``|robust z| > threshold`` (a score
    equal to the threshold is not flagged).

    Args:
        listings: Validated cleaned listings of one run.
        min_listings: Minimum valid listings per district to judge it.
        threshold: Robust z-score cutoff.

    Returns:
        The listings in input order; flagged ones are copies with
        ``is_price_outlier=True`` and an ``outlier_reason``.
    """
    by_district: dict[str, list[int]] = defaultdict(list)
    for index, listing in enumerate(listings):
        by_district[listing.district].append(index)

    marked = list(listings)
    for district, indexes in by_district.items():
        if len(indexes) < min_listings:
            continue
        values = [listings[i].price_per_sqm for i in indexes]
        median = statistics.median(values)
        for index, z_score in zip(indexes, robust_z_scores(values)):
            if abs(z_score) <= threshold:
                continue
            listing = listings[index]
            reason = outlier_reason(listing.price_per_sqm, median, z_score, district, len(indexes))
            marked[index] = listing.model_copy(update={"is_price_outlier": True, "outlier_reason": reason})
    return marked
