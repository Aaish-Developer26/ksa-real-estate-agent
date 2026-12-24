"""Unit tests for the synthetic price-history generator."""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import patch

import pytest

from scripts.seed_price_history import (
    POINTS_PER_DAY,
    SEED_LISTING_PREFIX,
    generate_price_walk,
    seed_price_history,
)
from src.core.exceptions import ConfigurationError

END = datetime(2026, 11, 4, tzinfo=timezone.utc)


def test_walk_is_deterministic() -> None:
    assert generate_price_walk("Olaya", 9500.0, 90, END) == generate_price_walk(
        "Olaya", 9500.0, 90, END
    )


def test_walk_shape_and_window() -> None:
    rows = generate_price_walk("KAFD", 14000.0, 90, END)
    assert len(rows) == 90 * POINTS_PER_DAY
    assert all(row["listing_id"].startswith(SEED_LISTING_PREFIX) for row in rows)
    assert min(row["recorded_at"] for row in rows).date() == datetime(2026, 8, 6).date()
    assert max(row["recorded_at"] for row in rows) < END


def test_walk_stays_near_median() -> None:
    rows = generate_price_walk("Al_Malqa", 7200.0, 90, END)
    prices = [row["price_per_sqm"] for row in rows]
    assert all(7200.0 * 0.8 < p < 7200.0 * 1.2 for p in prices)


async def test_seed_refuses_outside_development() -> None:
    with patch("scripts.seed_price_history.get_settings") as mock_settings:
        mock_settings.return_value.app_env = "production"
        with pytest.raises(ConfigurationError):
            await seed_price_history(days=90)
