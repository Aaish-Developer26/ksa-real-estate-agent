"""One-off cleanup: move pre-6E.3b "live" rows out of Live mode (never deletes).

Live mode still holds rows from runs made before portal-based sourcing
(Phase 6E.3b): index pages stored as listings, garbage districts such as
"Al Nakheel, North Riyadh", a yearly rent read as a SAR 33/m² sale price.

A row is legacy when it is live (``is_mock = false``) and any of:

* its run was created before the first live run whose raw listings carry a
  ``portal`` (the first portal-based sourcing run), or has no run row;
* it has no listing id, or its listing id is a URL;
* (cleaned / price history) no portal-sourced raw listing has its id.

Dry run by default: the rows are listed and nothing changes. ``--apply``
marks them ``is_mock = true`` in one transaction (moving them to Demo); rows
are never deleted and runs are not touched. Refuses to run when
``APP_ENV=production``.

Usage:
    poetry run python -m scripts.mark_legacy_live_rows            # dry run
    poetry run python -m scripts.mark_legacy_live_rows --apply    # after a pg_dump backup
"""

from __future__ import annotations

import argparse
import asyncio
from datetime import datetime
from typing import Any

from src.core.config import get_settings
from src.core.database import close_pool, get_pool, initialize_pool
from src.core.exceptions import ConfigurationError
from src.core.logging_setup import get_logger, setup_logging

logger = get_logger(__name__)

# The first live run whose raw listings carry a portal (6E.3b sourcing).
CUTOFF_SQL: str = """
SELECT MIN(a.created_at) FROM analysis_runs a
WHERE a.use_mock_data = FALSE
  AND EXISTS (SELECT 1 FROM raw_listings r WHERE r.run_id = a.run_id AND r.portal IS NOT NULL)
"""

# Listing ids that portal-based sourcing produced (the only trusted live ids).
_PORTAL_IDS: str = "SELECT r.listing_id FROM raw_listings r WHERE r.portal IS NOT NULL AND r.listing_id IS NOT NULL"

# $1 cutoff. Each query returns id, run_id, listing_id, district, detail, created_at.
LEGACY_SQL: dict[str, str] = {
    "raw_listings": """
SELECT r.id, r.run_id, r.listing_id, r.raw_location AS district,
       concat_ws(' | ', r.raw_price, r.raw_area, r.source_url) AS detail, a.created_at
FROM raw_listings r LEFT JOIN analysis_runs a USING (run_id)
WHERE r.is_mock = FALSE
  AND (a.created_at IS NULL OR a.created_at < $1 OR r.portal IS NULL
       OR r.listing_id IS NULL OR r.listing_id ~* '^https?://')
ORDER BY r.id
""",
    "cleaned_listings": f"""
SELECT c.id, c.run_id, c.listing_id, c.district,
       concat_ws(' | ', round(c.price_per_sqm)::text || ' SAR/m2', c.source_url) AS detail, a.created_at
FROM cleaned_listings c LEFT JOIN analysis_runs a USING (run_id)
WHERE c.is_mock = FALSE
  AND (a.created_at IS NULL OR a.created_at < $1 OR c.listing_id IS NULL
       OR c.listing_id ~* '^https?://' OR c.listing_id NOT IN ({_PORTAL_IDS}))
ORDER BY c.id
""",
    "price_history": f"""
SELECT p.id, NULL::text AS run_id, p.listing_id, p.district,
       round(p.price_per_sqm)::text || ' SAR/m2' AS detail, p.recorded_at AS created_at
FROM price_history p
WHERE p.is_mock = FALSE
  AND (p.recorded_at < $1 OR p.listing_id IS NULL OR p.listing_id ~* '^https?://'
       OR p.listing_id NOT IN ({_PORTAL_IDS}))
ORDER BY p.id
""",
}

APPLY_SQL: dict[str, str] = {
    table: f"UPDATE {table} SET is_mock = TRUE WHERE is_mock = FALSE AND id = ANY($1::int[])"
    for table in LEGACY_SQL
}


def ensure_not_production(app_env: str) -> None:
    """Refuse to touch a production database.

    Args:
        app_env: The configured APP_ENV.

    Raises:
        ConfigurationError: When APP_ENV is production.
    """
    if app_env == "production":
        raise ConfigurationError("mark_legacy_live_rows refuses to run with APP_ENV=production")


async def find_legacy_rows(pool: Any) -> tuple[datetime | None, dict[str, list[Any]]]:
    """Legacy live rows per table.

    Args:
        pool: asyncpg pool (or a compatible fake).

    Returns:
        (cutoff, table → rows); no rows when there is no portal-based run yet.
    """
    cutoff: datetime | None = await pool.fetchval(CUTOFF_SQL)
    if cutoff is None:
        return None, {table: [] for table in LEGACY_SQL}
    return cutoff, {table: list(await pool.fetch(sql, cutoff)) for table, sql in LEGACY_SQL.items()}


def log_rows(cutoff: datetime | None, rows: dict[str, list[Any]]) -> None:
    """List the legacy rows, one log line each.

    Args:
        cutoff: Creation time of the first portal-based live run.
        rows: table → legacy rows.
    """
    logger.info("Cutoff (first portal-based live run): %s", cutoff)
    for table, table_rows in rows.items():
        logger.info("%s: %d legacy live row(s)", table, len(table_rows))
        for row in table_rows:
            logger.info(
                "  %s id=%s run=%s listing=%s district=%s created=%s | %s",
                table, row["id"], (row["run_id"] or "-")[:8], row["listing_id"], row["district"],
                row["created_at"], row["detail"],
            )


async def apply_marks(pool: Any, rows: dict[str, list[Any]]) -> dict[str, str]:
    """Mark the rows is_mock = true in one transaction.

    Args:
        pool: asyncpg pool.
        rows: table → legacy rows.

    Returns:
        table → asyncpg status ("UPDATE n").
    """
    results: dict[str, str] = {}
    async with pool.acquire() as conn, conn.transaction():
        for table, table_rows in rows.items():
            results[table] = await conn.execute(APPLY_SQL[table], [int(row["id"]) for row in table_rows])
    return results


async def run(apply: bool) -> dict[str, list[Any]]:
    """Find, list and (with ``apply``) mark legacy live rows.

    Args:
        apply: Mark the rows; False = dry run.

    Returns:
        table → legacy rows found.
    """
    ensure_not_production(get_settings().app_env)
    await initialize_pool()
    try:
        pool = get_pool()
        cutoff, rows = await find_legacy_rows(pool)
        if cutoff is None:
            logger.warning("No portal-based live run found — nothing is treated as legacy")
        log_rows(cutoff, rows)
        if not apply:
            logger.info("DRY RUN — nothing changed. Re-run with --apply (after a pg_dump backup).")
        elif any(rows.values()):
            logger.info("Applied: %s", await apply_marks(pool, rows))
        return rows
    finally:
        await close_pool()


def main() -> None:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description="Move pre-6E.3b live rows to demo (is_mock = true).")
    parser.add_argument("--apply", action="store_true", help="mark the rows (default: dry run)")
    args = parser.parse_args()
    setup_logging("INFO")
    asyncio.run(run(apply=args.apply))


if __name__ == "__main__":
    main()
