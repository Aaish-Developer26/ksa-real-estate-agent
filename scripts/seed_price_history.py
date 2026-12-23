"""Seed synthetic price history for dashboard development.

Generates a daily random walk of price/m² around each district's current
median and stores it in the ``price_history`` hypertable. Development
only (``APP_ENV=development``) and idempotent: every run atomically
replaces previously seeded rows (listing_id prefix ``SEED-``), and the
walk is deterministic per district and calendar day.

Usage:
    poetry run python -m scripts.seed_price_history --days 90
"""

from __future__ import annotations

import argparse
import asyncio
import random
import zlib
from datetime import datetime, timedelta, timezone
from typing import Any

from src.core.config import get_settings
from src.core.database import close_pool, initialize_pool
from src.core.exceptions import ConfigurationError
from src.core.logging_setup import get_logger, setup_logging
from src.mcp_servers.postgres_server.analytics_repository import AnalyticsRepository

logger = get_logger(__name__)

SEED_LISTING_PREFIX = "SEED-"
POINTS_PER_DAY = 3
DAILY_VOLATILITY = 0.008  # ~0.8% daily drift shock
MEAN_REVERSION = 0.05  # pull back toward the district median each day
LISTING_NOISE = 0.015  # cross-sectional spread between same-day listings
SYNTHETIC_AREAS_SQM: list[float] = [180.0, 250.0, 320.0, 400.0, 600.0]

# Used only when cleaned_listings is empty (pipeline never run).
FALLBACK_DISTRICT_MEDIANS: dict[str, float] = {
    "Olaya": 9_500.0,
    "Al_Malqa": 7_200.0,
    "Al_Nakheel": 7_800.0,
    "Al_Rawdah": 5_200.0,
    "KAFD": 14_000.0,
    "Al_Naseem": 4_200.0,
    "Al_Shifa": 3_600.0,
    "Al_Wurud": 6_800.0,
}


def generate_price_walk(
    district: str,
    median_price_per_sqm: float,
    days: int,
    end_date: datetime,
) -> list[dict[str, Any]]:
    """Generate a mean-reverting random walk of price points for one district.

    The RNG is seeded from the district name, so identical inputs always
    produce identical rows.

    Args:
        district: Canonical district name.
        median_price_per_sqm: Anchor level in SAR/m².
        days: Number of calendar days to generate, ending the day before
            ``end_date``.
        end_date: Exclusive end (UTC midnight).

    Returns:
        ``days * POINTS_PER_DAY`` rows ready for ``price_history``.
    """
    rng = random.Random(zlib.crc32(district.encode("utf-8")))
    level = median_price_per_sqm * (1 + rng.uniform(-0.05, 0.05))
    rows: list[dict[str, Any]] = []
    for day_offset in range(days, 0, -1):
        reversion = MEAN_REVERSION * (median_price_per_sqm - level) / median_price_per_sqm
        level *= 1 + rng.gauss(0.0, DAILY_VOLATILITY) + reversion
        day_start = end_date - timedelta(days=day_offset)
        for point in range(POINTS_PER_DAY):
            price_per_sqm = round(level * (1 + rng.gauss(0.0, LISTING_NOISE)), 2)
            area = rng.choice(SYNTHETIC_AREAS_SQM)
            rows.append(
                {
                    "listing_id": f"{SEED_LISTING_PREFIX}{district}-{point:02d}",
                    "district": district,
                    "price_sar": round(price_per_sqm * area, 2),
                    "price_per_sqm": price_per_sqm,
                    "recorded_at": day_start + timedelta(hours=8 + 4 * point),
                }
            )
    return rows


async def _resolve_district_medians(repo: AnalyticsRepository) -> dict[str, float]:
    """Use live district medians, falling back to static baselines.

    Args:
        repo: Analytics repository.

    Returns:
        Mapping of district to median SAR/m².
    """
    medians = await repo.get_district_medians()
    if medians:
        return medians
    logger.warning(
        "No cleaned listings found; seeding fallback districts",
        extra={"district_count": len(FALLBACK_DISTRICT_MEDIANS)},
    )
    return dict(FALLBACK_DISTRICT_MEDIANS)


async def seed_price_history(days: int = 90) -> int:
    """Replace seeded price history with a fresh deterministic walk.

    Args:
        days: Number of days of history to generate.

    Returns:
        Number of rows written.

    Raises:
        ConfigurationError: If ``APP_ENV`` is not ``development``.
    """
    settings = get_settings()
    if settings.app_env != "development":
        raise ConfigurationError(
            "seed_price_history is development-only",
            context={"app_env": settings.app_env},
        )
    await initialize_pool()
    try:
        repo = AnalyticsRepository()
        medians = await _resolve_district_medians(repo)
        today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        rows = [
            row
            for district, median in sorted(medians.items())
            for row in generate_price_walk(district, median, days, today)
        ]
        written = await repo.replace_seeded_price_history(rows, SEED_LISTING_PREFIX)
    finally:
        await close_pool()
    logger.info(
        "Price history seeded",
        extra={"districts": sorted(medians), "days": days, "row_count": written},
    )
    return written


def main() -> None:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description="Seed synthetic price history (dev only).")
    parser.add_argument("--days", type=int, default=90, choices=range(1, 366), metavar="1-365")
    cli_args = parser.parse_args()
    setup_logging()
    asyncio.run(seed_price_history(days=cli_args.days))


if __name__ == "__main__":
    main()
