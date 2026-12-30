"""Read-side repository for dashboard analytics aggregations.

All aggregation runs in SQL (Postgres + TimescaleDB). ``cleaned_listings``
stores one row per (run_id, listing_id), so every listing query first
reduces to the latest snapshot of each listing via ``DISTINCT ON``.

Every query takes ``is_mock``: False = live data, True = demo (mock runs and
seeded price history), None = all. Medians and discounts are computed within
the selected mode only, so demo rows never skew live benchmarks.

Listing valuation (district benchmark, discount, "undervalued") is NOT done in
SQL: the latest snapshots are scored with ``src.tools.quant_tools`` — the same
functions the analyst and the report use — so every number matches (6E.3e).
"""

from __future__ import annotations

import statistics
from datetime import datetime, timedelta
from typing import Any

from src.core.config import get_settings
from src.core.database import get_pool
from src.core.exceptions import DataLayerError
from src.core.logging_setup import get_logger
from src.tools.quant_tools import (
    DistrictBenchmark,
    PricePoint,
    Valuation,
    district_benchmarks,
    value_listing,
)

logger = get_logger(__name__)

# Severities counted as "high risk" on the KPI strip.
HIGH_RISK_SEVERITIES: list[str] = ["high", "critical"]

# Flag types older runs stored that are no longer raised (6E.3d): RERA is not
# the Saudi regulator, and zone status is a market-level note. Never served.
RETIRED_FLAG_TYPES: tuple[str, ...] = ("missing_rera", "rera_unverified", "foreign_ownership_restricted")
_ACTIVE_FLAG = "cf.flag_type NOT IN ({})".format(", ".join(f"'{flag}'" for flag in RETIRED_FLAG_TYPES))

def _mode_filter(column: str, param: int) -> str:
    """SQL condition restricting ``column`` (is_mock) to a data mode.

    Args:
        column: Boolean column, e.g. ``cl.is_mock``.
        param: Positional parameter holding True (demo), False (live) or NULL (all).

    Returns:
        A condition that is always true when the parameter is NULL.
    """
    return f"(${param}::boolean IS NULL OR {column} = ${param}::boolean)"


def _latest_listings_cte(mode_param: int) -> str:
    """Latest snapshot per listing, restricted to one data mode.

    Args:
        mode_param: Positional parameter number of the is_mock filter.

    Returns:
        The ``latest`` CTE body.
    """
    return f"""
latest AS (
    SELECT DISTINCT ON (cl.listing_id)
        cl.listing_id, cl.run_id, cl.title_en, cl.source_url, cl.price_sar,
        cl.area_sqm, cl.price_per_sqm, cl.district,
        COALESCE(cl.property_type, 'other') AS property_type,
        cl.is_waqf, cl.normalized_at, cl.is_mock, cl.is_price_outlier, cl.outlier_reason,
        cl.ad_licence_number
    FROM cleaned_listings cl
    WHERE cl.price_per_sqm > 0 AND cl.district IS NOT NULL
      AND {_mode_filter("cl.is_mock", mode_param)}
    ORDER BY cl.listing_id, cl.created_at DESC, cl.id DESC
)
"""


# $1 is_mock — every latest snapshot, scored in Python (see module docstring)
_LATEST_SQL: str = f"WITH {_latest_listings_cte(1)} SELECT * FROM latest"

# $1 is_mock, $2 districts — price points for the analyst's benchmarks
_LATEST_POINTS_SQL: str = f"""
WITH {_latest_listings_cte(1)}
SELECT listing_id, district, price_per_sqm, is_price_outlier
FROM latest WHERE district = ANY($2::text[])
"""

# $1 severities, $2 is_mock
_KPI_SQL: str = f"""
WITH {_latest_listings_cte(2)}
SELECT
    (SELECT COUNT(*) FROM compliance_flags cf
        JOIN latest s ON s.listing_id = cf.listing_id AND s.run_id = cf.run_id
        WHERE cf.severity = ANY($1::text[]) AND {_ACTIVE_FLAG}) AS high_risk_flag_count,
    (SELECT MAX(completed_at) FROM analysis_runs
        WHERE status = 'completed' AND {_mode_filter("use_mock_data", 2)})
        AS last_run_at
"""

# $1 is_mock
_HEATMAP_SQL: str = f"""
WITH {_latest_listings_cte(1)}
SELECT district, property_type,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY price_per_sqm)
           AS median_price_per_sqm,
       COUNT(*) AS listing_count
FROM latest
GROUP BY district, property_type
ORDER BY district, property_type
"""

# $1 interval, $2 days, $3 district, $4 is_mock
_PRICE_HISTORY_SQL: str = f"""
SELECT time_bucket($1::interval, recorded_at) AS bucket,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY price_per_sqm)
           AS median_price_per_sqm,
       COUNT(*) AS sample_count
FROM price_history
WHERE recorded_at >= NOW() - make_interval(days => $2::int)
  AND ($3::text IS NULL OR district = $3::text)
  AND price_per_sqm > 0
  AND {_mode_filter("is_mock", 4)}
GROUP BY bucket
ORDER BY bucket
"""

# $1 interval, $2 days, $3 district, $4 is_mock
_GROUPED_PRICE_HISTORY_SQL: str = f"""
SELECT district,
       time_bucket($1::interval, recorded_at) AS bucket,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY price_per_sqm)
           AS median_price_per_sqm,
       COUNT(*) AS sample_count
FROM price_history
WHERE recorded_at >= NOW() - make_interval(days => $2::int)
  AND ($3::text IS NULL OR district = $3::text)
  AND price_per_sqm > 0
  AND district IS NOT NULL AND district <> ''
  AND {_mode_filter("is_mock", 4)}
GROUP BY district, bucket
ORDER BY district, bucket
"""

# $1 listing ids, $2 run ids (pairwise) — flags of one page of listings
_PAGE_FLAGS_SQL: str = f"""
SELECT cf.listing_id, cf.run_id, cf.flag_type, cf.severity, cf.description
FROM compliance_flags cf
JOIN unnest($1::text[], $2::text[]) AS k(listing_id, run_id)
  ON k.listing_id = cf.listing_id AND k.run_id = cf.run_id
WHERE {_ACTIVE_FLAG}
ORDER BY cf.id
"""

_LISTING_FLAGS_SQL: str = f"""
SELECT cf.id, cf.flag_type, cf.severity, cf.description, cf.flagged_at
FROM compliance_flags cf
WHERE cf.listing_id = $1 AND cf.run_id = $2 AND {_ACTIVE_FLAG}
ORDER BY cf.id
"""

# $1 is_mock
_META_SQL: str = f"""
WITH {_latest_listings_cte(1)}
SELECT 'district' AS kind, district AS value, COUNT(*) AS listing_count
FROM latest GROUP BY district
UNION ALL
SELECT 'property_type' AS kind, property_type AS value, COUNT(*) AS listing_count
FROM latest GROUP BY property_type
ORDER BY kind, value
"""

# $1 is_mock
_DISTRICTS_SQL: str = f"""
WITH {_latest_listings_cte(1)}
SELECT district, COUNT(*) AS listing_count
FROM latest
GROUP BY district
ORDER BY district
"""

# $1 is_mock
_DISTRICT_MEDIANS_SQL: str = f"""
WITH {_latest_listings_cte(1)}
SELECT district,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY price_per_sqm)
           AS median_price_per_sqm
FROM latest
GROUP BY district
"""


def _to_float(value: Any) -> float | None:
    """Convert a Decimal/float DB value to float, preserving NULL.

    Args:
        value: A numeric value returned by asyncpg, or None.

    Returns:
        The value as float, or None if the input was None.
    """
    return None if value is None else float(value)


def row_point(row: Any) -> PricePoint:
    """A latest-snapshot row as a valuation price point.

    Args:
        row: An asyncpg Record (or dict) with listing_id, district,
            price_per_sqm and is_price_outlier.

    Returns:
        The price point.
    """
    return PricePoint(
        listing_id=row["listing_id"],
        district=row["district"],
        price_per_sqm=float(row["price_per_sqm"]),
        is_price_outlier=bool(row.get("is_price_outlier")),
    )


ScoredRow = tuple[Any, Valuation]


def score_rows(rows: list[Any]) -> list[ScoredRow]:
    """Score latest snapshots with the shared benchmark and threshold.

    Args:
        rows: Every latest snapshot of one data mode (``_LATEST_SQL``).

    Returns:
        (row, valuation) pairs in input order.
    """
    settings = get_settings()
    points = [row_point(row) for row in rows]
    benchmarks = district_benchmarks(points, settings.outlier_min_district_listings)
    return [
        (row, value_listing(point, benchmarks, settings.undervalued_discount))
        for row, point in zip(rows, points, strict=True)
    ]


def filter_scored(
    scored: list[ScoredRow],
    district: str | None,
    property_type: str | None,
    min_discount_pct: float | None,
    exclude_outliers: bool,
) -> list[ScoredRow]:
    """Apply the Explorer filters, then sort by discount (no benchmark last).

    Args:
        scored: Output of :func:`score_rows`.
        district: Optional district filter.
        property_type: Optional property type filter.
        min_discount_pct: Minimum discount; listings without a benchmark
            never pass it.
        exclude_outliers: Leave out flagged price/m² outliers.

    Returns:
        Matching pairs, largest discount first, ties by listing id.
    """

    def keep(row: Any, value: Valuation) -> bool:
        if district is not None and row["district"] != district:
            return False
        if property_type is not None and row["property_type"] != property_type:
            return False
        if exclude_outliers and row.get("is_price_outlier"):
            return False
        if min_discount_pct is None:
            return True
        return value.discount_pct is not None and value.discount_pct >= min_discount_pct

    kept = [(row, value) for row, value in scored if keep(row, value)]
    return sorted(
        kept,
        key=lambda pair: (pair[1].discount_pct is None, -(pair[1].discount_pct or 0.0), pair[0]["listing_id"]),
    )


def _benchmark_fields(benchmark: DistrictBenchmark | None) -> dict[str, Any]:
    """API fields describing a listing's district benchmark.

    Args:
        benchmark: The benchmark, or None.

    Returns:
        district_median_price_per_sqm and benchmark_listing_count (None
        when the district has too few listings).
    """
    if benchmark is None:
        return {"district_median_price_per_sqm": None, "benchmark_listing_count": None}
    return {
        "district_median_price_per_sqm": benchmark.median_price_per_sqm,
        "benchmark_listing_count": benchmark.listing_count,
    }


def _listing_row_to_dict(row: Any, value: Valuation, flags: list[dict[str, Any]]) -> dict[str, Any]:
    """Map one latest snapshot and its valuation to a plain dict.

    Args:
        row: An asyncpg Record from ``_LATEST_SQL``.
        value: The listing's valuation (shared quant_tools rules).
        flags: Compliance flags for this listing's snapshot.

    Returns:
        A dict ready for ``AnalyticsListing.model_validate``.
    """
    return {
        "listing_id": row["listing_id"],
        "run_id": row["run_id"],
        "title_en": row["title_en"],
        "source_url": row["source_url"],
        "price_sar": _to_float(row["price_sar"]),
        "area_sqm": _to_float(row["area_sqm"]),
        "price_per_sqm": float(row["price_per_sqm"]),
        "district": row["district"],
        "property_type": row["property_type"],
        "is_waqf": bool(row["is_waqf"]),
        "ad_licence_number": row.get("ad_licence_number"),
        **_benchmark_fields(value.benchmark),
        "discount_vs_district_median_pct": value.discount_pct,
        # A flagged price/m² outlier is "suspect — verify", never an opportunity.
        "is_undervalued": value.is_undervalued,
        "is_price_outlier": bool(row.get("is_price_outlier")),
        "outlier_reason": row.get("outlier_reason"),
        "normalized_at": row["normalized_at"],
        "compliance_flags": flags,
    }


class AnalyticsRepository:
    """Async read-side queries backing the ``/api/v1/analytics`` router."""

    async def _fetch(self, operation: str, sql: str, *params: Any) -> list[Any]:
        """Run a read query, wrapping failures in ``DataLayerError``.

        Args:
            operation: Short operation name used in logs and error context.
            sql: The SQL statement to execute.
            *params: Positional query parameters.

        Returns:
            The list of asyncpg Records.

        Raises:
            DataLayerError: If the pool is unavailable or the query fails.
        """
        try:
            pool = get_pool()
            rows: list[Any] = await pool.fetch(sql, *params)
        except DataLayerError:
            raise
        except Exception as exc:
            logger.error(
                "Analytics query failed",
                exc_info=True,
                extra={"operation": operation},
            )
            raise DataLayerError(
                "Analytics query failed",
                context={"operation": operation, "error": str(exc)},
            ) from exc
        logger.debug(
            "Analytics query executed",
            extra={"operation": operation, "row_count": len(rows)},
        )
        return rows

    async def get_kpis(self, is_mock: bool | None = False) -> dict[str, Any]:
        """Compute headline KPIs over the latest snapshot of every listing.

        Args:
            is_mock: Data mode filter (False live, True demo, None all).

        Returns:
            A dict with total_listings, districts_covered,
            median_price_per_sqm, undervalued_count,
            high_risk_flag_count and last_run_at.

        Raises:
            DataLayerError: If the query fails.
        """
        scored = await self._scored(is_mock)
        rows = await self._fetch("get_kpis", _KPI_SQL, HIGH_RISK_SEVERITIES, is_mock)
        row = rows[0]
        last_run_at: datetime | None = row["last_run_at"]
        prices = [float(item["price_per_sqm"]) for item, _ in scored]
        return {
            "total_listings": len(scored),
            "districts_covered": len({item["district"] for item, _ in scored}),
            "median_price_per_sqm": statistics.median(prices) if prices else None,
            "undervalued_count": sum(value.is_undervalued for _, value in scored),
            "high_risk_flag_count": int(row["high_risk_flag_count"]),
            "last_run_at": last_run_at,
        }

    async def _scored(self, is_mock: bool | None) -> list[ScoredRow]:
        """Every latest snapshot of a data mode, scored (shared valuation).

        Args:
            is_mock: Data mode filter (False live, True demo, None all).

        Returns:
            (row, valuation) pairs.

        Raises:
            DataLayerError: If the query fails.
        """
        return score_rows(await self._fetch("get_latest_listings", _LATEST_SQL, is_mock))

    async def get_latest_price_points(
        self, districts: list[str], is_mock: bool | None
    ) -> list[PricePoint]:
        """Latest stored price point per listing, for the analyst's benchmarks.

        Same snapshot rule and filters as every dashboard query.

        Args:
            districts: Districts to load.
            is_mock: Data mode filter (False live, True demo, None all).

        Returns:
            One point per stored listing in those districts.

        Raises:
            DataLayerError: If the query fails.
        """
        rows = await self._fetch("get_latest_price_points", _LATEST_POINTS_SQL, is_mock, districts)
        return [row_point(row) for row in rows]

    async def get_price_heatmap(self, is_mock: bool | None = False) -> list[dict[str, Any]]:
        """Median price/m² and listing count per (district, property_type).

        Args:
            is_mock: Data mode filter (False live, True demo, None all).

        Returns:
            Heatmap cells ordered by district then property type.

        Raises:
            DataLayerError: If the query fails.
        """
        rows = await self._fetch("get_price_heatmap", _HEATMAP_SQL, is_mock)
        return [
            {
                "district": row["district"],
                "property_type": row["property_type"],
                "median_price_per_sqm": float(row["median_price_per_sqm"]),
                "listing_count": int(row["listing_count"]),
            }
            for row in rows
        ]

    async def get_price_history(
        self, district: str | None, days: int, bucket: timedelta, is_mock: bool | None = False
    ) -> list[dict[str, Any]]:
        """Bucketed median price/m² series using TimescaleDB ``time_bucket``.

        Args:
            district: Restrict to one district, or None for all districts.
            days: Look-back window in days from now.
            bucket: Bucket width.
            is_mock: Data mode filter (False live, True demo, None all).

        Returns:
            Points ordered by bucket start, oldest first.

        Raises:
            DataLayerError: If the query fails.
        """
        rows = await self._fetch(
            "get_price_history", _PRICE_HISTORY_SQL, bucket, days, district, is_mock
        )
        return [
            {
                "bucket": row["bucket"],
                "median_price_per_sqm": float(row["median_price_per_sqm"]),
                "sample_count": int(row["sample_count"]),
            }
            for row in rows
        ]

    async def get_grouped_price_history(
        self, district: str | None, days: int, bucket: timedelta, is_mock: bool | None = False
    ) -> list[dict[str, Any]]:
        """Bucketed median price/m² per district in a single query.

        Args:
            district: Restrict to one district, or None for every district.
            days: Look-back window in days from now.
            bucket: Bucket width.
            is_mock: Data mode filter (False live, True demo, None all).

        Returns:
            ``[{"district": str, "points": [point dicts]}]`` ordered by
            district, each series oldest bucket first.

        Raises:
            DataLayerError: If the query fails.
        """
        rows = await self._fetch(
            "get_grouped_price_history", _GROUPED_PRICE_HISTORY_SQL, bucket, days, district, is_mock
        )
        series: dict[str, list[dict[str, Any]]] = {}
        for row in rows:
            series.setdefault(row["district"], []).append(
                {
                    "bucket": row["bucket"],
                    "median_price_per_sqm": float(row["median_price_per_sqm"]),
                    "sample_count": int(row["sample_count"]),
                }
            )
        return [{"district": name, "points": points} for name, points in series.items()]

    async def get_scored_listings(
        self,
        district: str | None,
        property_type: str | None,
        min_discount_pct: float | None,
        limit: int,
        offset: int,
        is_mock: bool | None = False,
        exclude_outliers: bool = False,
    ) -> dict[str, Any]:
        """Page of listings scored against their district median price/m².

        Args:
            district: Optional district filter.
            property_type: Optional property type filter.
            min_discount_pct: Minimum discount vs district median, or None.
            limit: Page size.
            offset: Number of rows to skip.
            is_mock: Data mode filter (False live, True demo, None all).
            exclude_outliers: Leave out flagged price/m² outliers (used by
                the "undervalued only" filter).

        Returns:
            ``{"total": int, "items": [listing dicts]}`` sorted by
            discount descending (listings without a benchmark last).

        Raises:
            DataLayerError: If either query fails.
        """
        scored = await self._scored(is_mock)
        matched = filter_scored(scored, district, property_type, min_discount_pct, exclude_outliers)
        page = matched[offset : offset + limit]
        if not page:
            return {"total": len(matched), "items": []}
        flag_rows = await self._fetch(
            "get_page_flags",
            _PAGE_FLAGS_SQL,
            [row["listing_id"] for row, _ in page],
            [row["run_id"] for row, _ in page],
        )
        flags: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for flag in flag_rows:
            flags.setdefault((flag["listing_id"], flag["run_id"]), []).append(
                {"flag_type": flag["flag_type"], "severity": flag["severity"], "description": flag["description"]}
            )
        items = [
            _listing_row_to_dict(row, value, flags.get((row["listing_id"], row["run_id"]), []))
            for row, value in page
        ]
        return {"total": len(matched), "items": items}

    async def get_listing_detail(
        self, listing_id: str, is_mock: bool | None = False
    ) -> dict[str, Any] | None:
        """Latest snapshot of one listing, scored, with its compliance flags.

        Args:
            listing_id: The listing to fetch.
            is_mock: Data mode filter (False live, True demo, None all).

        Returns:
            A listing dict including flag ids and ``flagged_at``, or None
            if the listing has no scoreable snapshot (missing, no district,
            or no price/m²).

        Raises:
            DataLayerError: If either query fails.
        """
        match = [(row, value) for row, value in await self._scored(is_mock) if row["listing_id"] == listing_id]
        if not match:
            return None
        row, value = match[0]
        flag_rows = await self._fetch(
            "get_listing_flags", _LISTING_FLAGS_SQL, listing_id, row["run_id"]
        )
        flags = [
            {
                "id": int(flag["id"]),
                "flag_type": flag["flag_type"],
                "severity": flag["severity"],
                "description": flag["description"],
                "flagged_at": flag["flagged_at"],
            }
            for flag in flag_rows
        ]
        return _listing_row_to_dict(row, value, flags)

    async def get_meta(self, is_mock: bool | None = False) -> dict[str, list[dict[str, Any]]]:
        """Filter options: districts and property types with listing counts.

        Args:
            is_mock: Data mode filter (False live, True demo, None all).

        Returns:
            ``{"districts": [...], "property_types": [...]}``, each sorted
            by name.

        Raises:
            DataLayerError: If the query fails.
        """
        rows = await self._fetch("get_meta", _META_SQL, is_mock)
        meta: dict[str, list[dict[str, Any]]] = {"districts": [], "property_types": []}
        for row in rows:
            count = int(row["listing_count"])
            if row["kind"] == "district":
                meta["districts"].append({"district": row["value"], "listing_count": count})
            else:
                meta["property_types"].append({"property_type": row["value"], "listing_count": count})
        return meta

    async def get_districts(self, is_mock: bool | None = False) -> list[dict[str, Any]]:
        """Districts that currently have listings, for filter dropdowns.

        Args:
            is_mock: Data mode filter (False live, True demo, None all).

        Returns:
            ``[{"district": str, "listing_count": int}]`` sorted by name.

        Raises:
            DataLayerError: If the query fails.
        """
        rows = await self._fetch("get_districts", _DISTRICTS_SQL, is_mock)
        return [
            {"district": row["district"], "listing_count": int(row["listing_count"])}
            for row in rows
        ]

    async def get_district_medians(self, is_mock: bool | None = True) -> dict[str, float]:
        """Median price/m² per district over the latest listing snapshots.

        Args:
            is_mock: Data mode filter; defaults to demo (the seeder anchors on demo data).

        Returns:
            Mapping of district name to median price/m².

        Raises:
            DataLayerError: If the query fails.
        """
        rows = await self._fetch("get_district_medians", _DISTRICT_MEDIANS_SQL, is_mock)
        return {row["district"]: float(row["median_price_per_sqm"]) for row in rows}

    async def replace_seeded_price_history(
        self, rows: list[dict[str, Any]], listing_id_prefix: str
    ) -> int:
        """Atomically replace all synthetic price history rows.

        Deletes every row whose listing_id starts with ``listing_id_prefix``
        and inserts ``rows`` in the same transaction, so re-running the
        seeder never duplicates data. Seeded rows are always demo (is_mock).

        Args:
            rows: Dicts with listing_id, district, price_sar,
                price_per_sqm and recorded_at (datetime).
            listing_id_prefix: Prefix that marks synthetic rows.

        Returns:
            Number of rows inserted.

        Raises:
            DataLayerError: If the transaction fails.
        """
        try:
            pool = get_pool()
            async with pool.acquire() as conn, conn.transaction():
                await conn.execute(
                    "DELETE FROM price_history WHERE listing_id LIKE $1 || '%'",
                    listing_id_prefix,
                )
                await conn.executemany(
                    "INSERT INTO price_history "
                    "(listing_id, district, price_sar, price_per_sqm, recorded_at, is_mock) "
                    "VALUES ($1, $2, $3, $4, $5, TRUE)",
                    [
                        (
                            row["listing_id"],
                            row["district"],
                            row["price_sar"],
                            row["price_per_sqm"],
                            row["recorded_at"],
                        )
                        for row in rows
                    ],
                )
        except DataLayerError:
            raise
        except Exception as exc:
            logger.error("Failed to replace seeded price history", exc_info=True)
            raise DataLayerError(
                "Failed to replace seeded price history",
                context={"prefix": listing_id_prefix, "error": str(exc)},
            ) from exc
        logger.info("Seeded price history replaced", extra={"row_count": len(rows)})
        return len(rows)
