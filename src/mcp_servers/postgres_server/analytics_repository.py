"""Read-side repository for dashboard analytics aggregations.

All aggregation runs in SQL (Postgres + TimescaleDB). ``cleaned_listings``
stores one row per (run_id, listing_id), so every listing query first
reduces to the latest snapshot of each listing via ``DISTINCT ON``.

Every query takes ``is_mock``: False = live data, True = demo (mock runs and
seeded price history), None = all. Medians and discounts are computed within
the selected mode only, so demo rows never skew live benchmarks.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any

from src.core.database import get_pool
from src.core.exceptions import DataLayerError
from src.core.logging_setup import get_logger

logger = get_logger(__name__)

# Matches the Analyst agent rule: >= 20% below the district benchmark.
UNDERVALUED_DISCOUNT_PCT: float = 20.0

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


def _scored_listings_cte(mode_param: int) -> str:
    """Latest snapshots scored against their district median (same data mode).

    Args:
        mode_param: Positional parameter number of the is_mock filter.

    Returns:
        The ``latest``, ``district_medians`` and ``scored`` CTE bodies.
    """
    return (
        _latest_listings_cte(mode_param)
        + """,
district_medians AS (
    SELECT district,
           percentile_cont(0.5) WITHIN GROUP (ORDER BY price_per_sqm)
               AS median_price_per_sqm
    FROM latest
    GROUP BY district
),
scored AS (
    SELECT l.*,
           dm.median_price_per_sqm AS district_median_price_per_sqm,
           ROUND(((1 - l.price_per_sqm / dm.median_price_per_sqm) * 100)::numeric, 2)
               AS discount_pct
    FROM latest l
    JOIN district_medians dm USING (district)
)
"""
    )


# $1 threshold, $2 severities, $3 is_mock
_KPI_SQL: str = f"""
WITH {_scored_listings_cte(3)}
SELECT
    (SELECT COUNT(*) FROM scored) AS total_listings,
    (SELECT COUNT(DISTINCT district) FROM scored) AS districts_covered,
    (SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY price_per_sqm) FROM scored)
        AS median_price_per_sqm,
    (SELECT COUNT(*) FROM scored
        WHERE discount_pct >= $1::double precision AND NOT is_price_outlier)
        AS undervalued_count,
    (SELECT COUNT(*) FROM compliance_flags cf
        JOIN scored s ON s.listing_id = cf.listing_id AND s.run_id = cf.run_id
        WHERE cf.severity = ANY($2::text[]) AND {_ACTIVE_FLAG}) AS high_risk_flag_count,
    (SELECT MAX(completed_at) FROM analysis_runs
        WHERE status = 'completed' AND {_mode_filter("use_mock_data", 3)})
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

# $1 district, $2 property_type, $3 min discount, $4 is_mock, $5 exclude outliers
# (page adds $6 limit, $7 offset)
_LISTINGS_FILTERED_CTE: str = (
    _scored_listings_cte(4)
    + """,
filtered AS (
    SELECT * FROM scored
    WHERE ($1::text IS NULL OR district = $1::text)
      AND ($2::text IS NULL OR property_type = $2::text)
      AND ($3::double precision IS NULL OR discount_pct >= $3::double precision)
      AND (NOT $5::boolean OR NOT is_price_outlier)
)
"""
)

_LISTINGS_COUNT_SQL: str = f"WITH {_LISTINGS_FILTERED_CTE} SELECT COUNT(*) FROM filtered"

_LISTINGS_PAGE_SQL: str = f"""
WITH {_LISTINGS_FILTERED_CTE}
SELECT f.*, fl.compliance_flags
FROM filtered f
LEFT JOIN LATERAL (
    SELECT COALESCE(
        json_agg(
            json_build_object(
                'flag_type', cf.flag_type,
                'severity', cf.severity,
                'description', cf.description
            ) ORDER BY cf.id
        ),
        '[]'::json
    ) AS compliance_flags
    FROM compliance_flags cf
    WHERE cf.listing_id = f.listing_id AND cf.run_id = f.run_id AND {_ACTIVE_FLAG}
) fl ON TRUE
ORDER BY f.discount_pct DESC, f.listing_id
LIMIT $6 OFFSET $7
"""

# $1 listing_id, $2 is_mock
_LISTING_DETAIL_SQL: str = f"""
WITH {_scored_listings_cte(2)}
SELECT * FROM scored WHERE listing_id = $1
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


def _decode_flags(value: Any) -> list[dict[str, Any]]:
    """Decode the aggregated compliance-flags JSON column.

    Args:
        value: JSON text (asyncpg's default for ``json``) or an
            already-decoded list.

    Returns:
        A list of flag dicts; empty if the value is NULL.
    """
    if value is None:
        return []
    if isinstance(value, str):
        decoded: list[dict[str, Any]] = json.loads(value)
        return decoded
    return list(value)


def _listing_row_to_dict(row: Any, flags: list[dict[str, Any]]) -> dict[str, Any]:
    """Map one scored-listing row to a plain dict with float numerics.

    Args:
        row: An asyncpg Record from ``_LISTINGS_PAGE_SQL`` or
            ``_LISTING_DETAIL_SQL``.
        flags: Compliance flags already decoded for this listing.

    Returns:
        A dict ready for ``AnalyticsListing.model_validate``.
    """
    discount = _to_float(row["discount_pct"]) or 0.0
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
        "district_median_price_per_sqm": float(row["district_median_price_per_sqm"]),
        "discount_vs_district_median_pct": discount,
        # A flagged price/m² outlier is "suspect — verify", never an opportunity.
        "is_undervalued": discount >= UNDERVALUED_DISCOUNT_PCT and not row.get("is_price_outlier"),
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
        rows = await self._fetch(
            "get_kpis", _KPI_SQL, UNDERVALUED_DISCOUNT_PCT, HIGH_RISK_SEVERITIES, is_mock
        )
        row = rows[0]
        last_run_at: datetime | None = row["last_run_at"]
        return {
            "total_listings": int(row["total_listings"]),
            "districts_covered": int(row["districts_covered"]),
            "median_price_per_sqm": _to_float(row["median_price_per_sqm"]),
            "undervalued_count": int(row["undervalued_count"]),
            "high_risk_flag_count": int(row["high_risk_flag_count"]),
            "last_run_at": last_run_at,
        }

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
            discount descending.

        Raises:
            DataLayerError: If either query fails.
        """
        filters = (district, property_type, min_discount_pct, is_mock, exclude_outliers)
        count_rows = await self._fetch("count_scored_listings", _LISTINGS_COUNT_SQL, *filters)
        total = int(count_rows[0][0])
        if total == 0 or offset >= total:
            return {"total": total, "items": []}
        rows = await self._fetch(
            "get_scored_listings", _LISTINGS_PAGE_SQL, *filters, limit, offset
        )
        items = [_listing_row_to_dict(row, _decode_flags(row["compliance_flags"])) for row in rows]
        return {"total": total, "items": items}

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
        rows = await self._fetch("get_listing_detail", _LISTING_DETAIL_SQL, listing_id, is_mock)
        if not rows:
            return None
        row = rows[0]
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
        return _listing_row_to_dict(row, flags)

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
