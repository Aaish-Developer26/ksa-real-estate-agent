"""One-off cleanup: remove two live listings stored under the wrong district.

Both were stored before the 6E.3d Riyadh-context rule:

* ``BAYUT-88102409`` — title "Al Yasmin, North Riyadh", stored as Olaya.
* ``BAYUT-88053218`` — "Al Nakhil, Rumah" (outside Riyadh), stored as Al Nakheel.

They skew the Olaya and Al Nakheel benchmarks. Sourcing now rejects both
(``unknown_district`` / ``not_riyadh``), so they will not come back.

Dry run by default: the rows are listed and nothing changes. ``--apply``
deletes their live ``cleaned_listings`` and ``price_history`` rows in one
transaction (rolled back on any error). ``raw_listings`` (the sourced
evidence) and runs are never touched. They are deleted rather than marked
``is_mock = true`` because marking would move them into the Demo benchmarks.
Refuses to run when ``APP_ENV=production``.

Usage:
    poetry run python -m scripts.remove_misplaced_live_listings            # dry run
    poetry run python -m scripts.remove_misplaced_live_listings --apply    # delete; take a pg_dump first
"""

from __future__ import annotations

import argparse
import asyncio
from typing import Any

from src.core.config import get_settings
from src.core.database import close_pool, get_pool, initialize_pool
from src.core.exceptions import ConfigurationError
from src.core.logging_setup import get_logger, setup_logging

logger = get_logger(__name__)

# listing id → why it is wrong.
MISPLACED: dict[str, str] = {
    "BAYUT-88102409": "title says Al Yasmin, North Riyadh — stored as Olaya",
    "BAYUT-88053218": "Al Nakhil, Rumah (outside Riyadh) — stored as Al Nakheel",
}

TABLES: tuple[str, ...] = ("cleaned_listings", "price_history")

# $1 listing ids. Live rows only.
SELECT_SQL: dict[str, str] = {
    "cleaned_listings": """
SELECT id, run_id, listing_id, district, round(price_per_sqm)::text || ' SAR/m2' AS detail, created_at
FROM cleaned_listings WHERE is_mock = FALSE AND listing_id = ANY($1::text[]) ORDER BY id
""",
    "price_history": """
SELECT id, NULL::text AS run_id, listing_id, district, round(price_per_sqm)::text || ' SAR/m2' AS detail,
       recorded_at AS created_at
FROM price_history WHERE is_mock = FALSE AND listing_id = ANY($1::text[]) ORDER BY id
""",
}

# $1 row ids, $2 listing ids — both must match, so nothing else can be deleted.
DELETE_SQL: dict[str, str] = {
    table: f"DELETE FROM {table} WHERE is_mock = FALSE AND id = ANY($1::int[]) AND listing_id = ANY($2::text[])"
    for table in TABLES
}


def ensure_not_production(app_env: str) -> None:
    """Refuse to touch a production database.

    Args:
        app_env: The configured APP_ENV.

    Raises:
        ConfigurationError: When APP_ENV is production.
    """
    if app_env == "production":
        raise ConfigurationError("remove_misplaced_live_listings refuses to run with APP_ENV=production")


async def find_rows(pool: Any) -> dict[str, list[Any]]:
    """Live rows of the misplaced listings, per table.

    Args:
        pool: asyncpg pool (or a compatible fake).

    Returns:
        table → rows.
    """
    ids = list(MISPLACED)
    return {table: list(await pool.fetch(sql, ids)) for table, sql in SELECT_SQL.items()}


def log_rows(rows: dict[str, list[Any]]) -> None:
    """List the rows, one log line each.

    Args:
        rows: table → rows.
    """
    for listing_id, reason in MISPLACED.items():
        logger.info("%s: %s", listing_id, reason)
    for table, table_rows in rows.items():
        logger.info("%s: %d live row(s)", table, len(table_rows))
        for row in table_rows:
            logger.info(
                "  %s id=%s run=%s listing=%s district=%s created=%s | %s",
                table, row["id"], (row["run_id"] or "-")[:8], row["listing_id"], row["district"],
                row["created_at"], row["detail"],
            )


def _affected(status: str) -> int:
    """Row count from an asyncpg status such as "DELETE 3".

    Args:
        status: Command status returned by ``execute``.

    Returns:
        The number of affected rows (0 if the status has no count).
    """
    last = status.rsplit(" ", 1)[-1]
    return int(last) if last.isdigit() else 0


async def delete_rows(pool: Any, rows: dict[str, list[Any]]) -> dict[str, int]:
    """Delete the rows in one transaction; roll back on any error.

    Args:
        pool: asyncpg pool.
        rows: table → rows from :func:`find_rows`.

    Returns:
        table → rows deleted.

    Raises:
        Exception: Re-raised after logging when a delete fails (rolled back).
    """
    deleted: dict[str, int] = {}
    try:
        async with pool.acquire() as conn, conn.transaction():
            for table in TABLES:
                ids = [int(row["id"]) for row in rows.get(table, [])]
                deleted[table] = _affected(await conn.execute(DELETE_SQL[table], ids, list(MISPLACED)))
    except Exception:
        logger.error("Delete failed — transaction rolled back, nothing was deleted", exc_info=True)
        raise
    return deleted


async def run(apply: bool) -> dict[str, list[Any]]:
    """Find, list and (with ``apply``) delete the misplaced live rows.

    Args:
        apply: Change the database; False = dry run.

    Returns:
        table → rows found.
    """
    ensure_not_production(get_settings().app_env)
    await initialize_pool()
    try:
        pool = get_pool()
        rows = await find_rows(pool)
        log_rows(rows)
        if not apply:
            logger.info("DRY RUN — nothing changed (--apply would delete the rows above; raw_listings untouched).")
        elif not any(rows.values()):
            logger.info("Nothing to delete")
        else:
            deleted = await delete_rows(pool, rows)
            logger.info("Deleted: %s (raw_listings untouched)", ", ".join(f"{t} {n}" for t, n in deleted.items()))
        return rows
    finally:
        await close_pool()


def main() -> None:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description="Remove two live listings stored under the wrong district.")
    parser.add_argument("--apply", action="store_true", help="delete the rows (default: dry run)")
    args = parser.parse_args()
    setup_logging("INFO")
    asyncio.run(run(apply=args.apply))


if __name__ == "__main__":
    main()
