"""Unit tests for the /api/v1/analytics router.

The repository is replaced through ``app.dependency_overrides`` with an
in-memory fake, covering both an empty database and a seeded one.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest
from fastapi.testclient import TestClient

from src.api.dependencies import get_analytics_repository
from src.api.main import app
from src.core.exceptions import DataLayerError

client = TestClient(app, raise_server_exceptions=False)
BASE = "/api/v1/analytics"
LAST_RUN = datetime(2026, 11, 1, 9, 30, tzinfo=timezone.utc)


def _listing(listing_id: str, district: str, discount: float, flags: list[Any]) -> dict[str, Any]:
    return {
        "listing_id": listing_id,
        "run_id": "run-1",
        "title_en": f"Villa {listing_id}",
        "source_url": None,
        "price_sar": 2_000_000.0,
        "area_sqm": 300.0,
        "price_per_sqm": 6_666.67,
        "district": district,
        "property_type": "villa",
        "rera_number": "RERA-1",
        "is_waqf": False,
        "is_foreign_ownership_restricted": False,
        "district_median_price_per_sqm": 8_000.0,
        "discount_vs_district_median_pct": discount,
        "is_undervalued": discount >= 20.0,
        "compliance_flags": flags,
    }


class FakeAnalyticsRepository:
    """In-memory stand-in for AnalyticsRepository; records call kwargs."""

    def __init__(self, seeded: bool) -> None:
        self.seeded = seeded
        self.calls: dict[str, dict[str, Any]] = {}

    async def get_kpis(self, is_mock: bool | None = False) -> dict[str, Any]:
        self.calls["get_kpis"] = {"is_mock": is_mock}
        if not self.seeded:
            return {
                "total_listings": 0, "districts_covered": 0, "median_price_per_sqm": None,
                "undervalued_count": 0, "high_risk_flag_count": 0, "last_run_at": None,
            }
        return {
            "total_listings": 3, "districts_covered": 2, "median_price_per_sqm": 7_500.0,
            "undervalued_count": 1, "high_risk_flag_count": 2, "last_run_at": LAST_RUN,
        }

    async def get_price_heatmap(self, is_mock: bool | None = False) -> list[dict[str, Any]]:
        self.calls["get_price_heatmap"] = {"is_mock": is_mock}
        if not self.seeded:
            return []
        return [
            {"district": "Olaya", "property_type": "villa",
             "median_price_per_sqm": 9_500.0, "listing_count": 2},
            {"district": "KAFD", "property_type": "office",
             "median_price_per_sqm": 14_000.0, "listing_count": 1},
        ]

    async def get_price_history(self, **kwargs: Any) -> list[dict[str, Any]]:
        self.calls["get_price_history"] = kwargs
        if not self.seeded:
            return []
        start = datetime(2026, 10, 1, tzinfo=timezone.utc)
        return [
            {"bucket": start + timedelta(days=i),
             "median_price_per_sqm": 9_000.0 + i, "sample_count": 3}
            for i in range(3)
        ]

    async def get_scored_listings(self, **kwargs: Any) -> dict[str, Any]:
        self.calls["get_scored_listings"] = kwargs
        if not self.seeded:
            return {"total": 0, "items": []}
        flag = {"flag_type": "missing_rera", "severity": "high", "description": "No RERA"}
        return {
            "total": 2,
            "items": [
                _listing("RYD-1", "Olaya", 25.5, [flag]),
                _listing("RYD-2", "Olaya", 4.0, []),
            ],
        }

    async def get_districts(self, is_mock: bool | None = False) -> list[dict[str, Any]]:
        self.calls["get_districts"] = {"is_mock": is_mock}
        if not self.seeded:
            return []
        return [{"district": "KAFD", "listing_count": 1},
                {"district": "Olaya", "listing_count": 2}]

    async def get_grouped_price_history(self, **kwargs: Any) -> list[dict[str, Any]]:
        self.calls["get_grouped_price_history"] = kwargs
        if not self.seeded:
            return []
        start = datetime(2026, 10, 1, tzinfo=timezone.utc)
        return [
            {"district": d, "points": [{"bucket": start, "median_price_per_sqm": m,
                                        "sample_count": 3}]}
            for d, m in (("KAFD", 14_000.0), ("Olaya", 9_500.0))
        ]

    async def get_listing_detail(self, listing_id: str, is_mock: bool | None = False) -> dict[str, Any] | None:
        self.calls["get_listing_detail"] = {"listing_id": listing_id, "is_mock": is_mock}
        if not self.seeded or listing_id != "RYD-1":
            return None
        flag = {"id": 7, "flag_type": "missing_rera", "severity": "high",
                "description": "No RERA", "flagged_at": LAST_RUN}
        return {**_listing("RYD-1", "Olaya", 25.5, [flag]), "normalized_at": LAST_RUN}

    async def get_meta(self, is_mock: bool | None = False) -> dict[str, list[dict[str, Any]]]:
        self.calls["get_meta"] = {"is_mock": is_mock}
        if not self.seeded:
            return {"districts": [], "property_types": []}
        return {
            "districts": [{"district": "KAFD", "listing_count": 1},
                          {"district": "Olaya", "listing_count": 2}],
            "property_types": [{"property_type": "office", "listing_count": 1},
                               {"property_type": "villa", "listing_count": 2}],
        }


@pytest.fixture
def empty_repo() -> Iterator[FakeAnalyticsRepository]:
    repo = FakeAnalyticsRepository(seeded=False)
    app.dependency_overrides[get_analytics_repository] = lambda: repo
    yield repo
    app.dependency_overrides.clear()


@pytest.fixture
def seeded_repo() -> Iterator[FakeAnalyticsRepository]:
    repo = FakeAnalyticsRepository(seeded=True)
    app.dependency_overrides[get_analytics_repository] = lambda: repo
    yield repo
    app.dependency_overrides.clear()


# ── /kpis ─────────────────────────────────────────────────────


def test_kpis_empty_db(empty_repo: FakeAnalyticsRepository) -> None:
    resp = client.get(f"{BASE}/kpis")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_listings"] == 0
    assert data["median_price_per_sqm"] is None
    assert data["last_run_at"] is None
    assert data["undervalued_threshold_pct"] == 20.0
    assert data["currency"] == "SAR"


def test_kpis_seeded(seeded_repo: FakeAnalyticsRepository) -> None:
    data = client.get(f"{BASE}/kpis").json()
    assert data["total_listings"] == 3
    assert data["districts_covered"] == 2
    assert data["median_price_per_sqm"] == 7_500.0
    assert data["undervalued_count"] == 1
    assert data["high_risk_flag_count"] == 2
    assert data["last_run_at"].startswith("2026-11-01T09:30")


# ── /heatmap ──────────────────────────────────────────────────


def test_heatmap_empty_db(empty_repo: FakeAnalyticsRepository) -> None:
    resp = client.get(f"{BASE}/heatmap")
    assert resp.status_code == 200
    assert resp.json() == {"cells": [], "districts": [], "property_types": []}


def test_heatmap_seeded(seeded_repo: FakeAnalyticsRepository) -> None:
    data = client.get(f"{BASE}/heatmap").json()
    assert len(data["cells"]) == 2
    assert data["districts"] == ["KAFD", "Olaya"]
    assert data["property_types"] == ["office", "villa"]


# ── /price-history ────────────────────────────────────────────


def test_price_history_empty_db(empty_repo: FakeAnalyticsRepository) -> None:
    resp = client.get(f"{BASE}/price-history")
    assert resp.status_code == 200
    data = resp.json()
    assert data["points"] == []
    assert data["days"] == 90
    assert data["bucket"] == "1d"
    assert empty_repo.calls["get_price_history"] == {
        "district": None, "days": 90, "bucket": timedelta(days=1), "is_mock": False,
    }


def test_price_history_seeded_with_filters(seeded_repo: FakeAnalyticsRepository) -> None:
    resp = client.get(f"{BASE}/price-history", params={"district": "Olaya", "days": 30, "bucket": "7d"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["district"] == "Olaya"
    assert len(data["points"]) == 3
    assert data["points"][0]["median_price_per_sqm"] == 9_000.0
    assert seeded_repo.calls["get_price_history"]["bucket"] == timedelta(days=7)


@pytest.mark.parametrize(
    "params",
    [{"days": 0}, {"days": 366}, {"bucket": "2d"}, {"district": "Olaya; DROP TABLE"}],
)
def test_price_history_rejects_invalid_params(
    empty_repo: FakeAnalyticsRepository, params: dict[str, Any]
) -> None:
    assert client.get(f"{BASE}/price-history", params=params).status_code == 422


def test_price_history_bucket_wider_than_window_is_400(empty_repo: FakeAnalyticsRepository) -> None:
    resp = client.get(f"{BASE}/price-history", params={"days": 3, "bucket": "7d"})
    assert resp.status_code == 400
    assert "wider" in resp.json()["detail"]


def test_price_history_grouped_empty_db(empty_repo: FakeAnalyticsRepository) -> None:
    resp = client.get(f"{BASE}/price-history", params={"group_by": "district"})
    assert resp.status_code == 200
    assert resp.json() == {"district": None, "days": 90, "bucket": "1d",
                           "group_by": "district", "series": []}
    assert "get_price_history" not in empty_repo.calls


def test_price_history_grouped_seeded(seeded_repo: FakeAnalyticsRepository) -> None:
    resp = client.get(f"{BASE}/price-history",
                      params={"group_by": "district", "days": 30, "bucket": "7d"})
    assert resp.status_code == 200
    data = resp.json()
    assert [s["district"] for s in data["series"]] == ["KAFD", "Olaya"]
    assert data["series"][0]["points"][0]["median_price_per_sqm"] == 14_000.0
    assert seeded_repo.calls["get_grouped_price_history"] == {
        "district": None, "days": 30, "bucket": timedelta(days=7), "is_mock": False,
    }


def test_price_history_ungrouped_shape_unchanged(seeded_repo: FakeAnalyticsRepository) -> None:
    data = client.get(f"{BASE}/price-history").json()
    assert set(data) == {"district", "days", "bucket", "points"}


def test_price_history_rejects_unknown_group_by(empty_repo: FakeAnalyticsRepository) -> None:
    assert client.get(f"{BASE}/price-history", params={"group_by": "type"}).status_code == 422


def test_price_history_grouped_bucket_wider_than_window_is_400(
    empty_repo: FakeAnalyticsRepository,
) -> None:
    resp = client.get(f"{BASE}/price-history",
                      params={"group_by": "district", "days": 3, "bucket": "7d"})
    assert resp.status_code == 400


# ── /listings ─────────────────────────────────────────────────


def test_listings_empty_db(empty_repo: FakeAnalyticsRepository) -> None:
    resp = client.get(f"{BASE}/listings")
    assert resp.status_code == 200
    assert resp.json() == {"total": 0, "limit": 50, "offset": 0, "items": []}


def test_listings_seeded(seeded_repo: FakeAnalyticsRepository) -> None:
    resp = client.get(f"{BASE}/listings", params={"district": "Olaya", "limit": 10, "offset": 0})
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 2
    first = data["items"][0]
    assert first["discount_vs_district_median_pct"] == 25.5
    assert first["is_undervalued"] is True
    assert first["compliance_flags"][0]["severity"] == "high"
    assert seeded_repo.calls["get_scored_listings"]["min_discount_pct"] is None


def test_listings_undervalued_only_applies_threshold(seeded_repo: FakeAnalyticsRepository) -> None:
    client.get(f"{BASE}/listings", params={"undervalued_only": True, "min_discount_pct": 5})
    assert seeded_repo.calls["get_scored_listings"]["min_discount_pct"] == 20.0
    client.get(f"{BASE}/listings", params={"undervalued_only": True, "min_discount_pct": 30})
    assert seeded_repo.calls["get_scored_listings"]["min_discount_pct"] == 30.0


@pytest.mark.parametrize(
    "params",
    [{"limit": 0}, {"limit": 201}, {"offset": -1}, {"min_discount_pct": 101},
     {"property_type": "Villa!"}],
)
def test_listings_rejects_invalid_params(
    empty_repo: FakeAnalyticsRepository, params: dict[str, Any]
) -> None:
    assert client.get(f"{BASE}/listings", params=params).status_code == 422


def test_listings_items_include_normalized_at(seeded_repo: FakeAnalyticsRepository) -> None:
    item = client.get(f"{BASE}/listings").json()["items"][0]
    assert "normalized_at" in item
    assert item["normalized_at"] is None


# ── /listings/{listing_id} ────────────────────────────────────


def test_listing_detail_empty_db_is_404(empty_repo: FakeAnalyticsRepository) -> None:
    resp = client.get(f"{BASE}/listings/RYD-1")
    assert resp.status_code == 404
    assert resp.json()["detail"] == "Listing 'RYD-1' not found"


def test_listing_detail_seeded(seeded_repo: FakeAnalyticsRepository) -> None:
    resp = client.get(f"{BASE}/listings/RYD-1")
    assert resp.status_code == 200
    data = resp.json()
    assert data["listing_id"] == "RYD-1"
    assert data["normalized_at"].startswith("2026-11-01T09:30")
    flag = data["compliance_flags"][0]
    assert flag["id"] == 7
    assert flag["severity"] == "high"
    assert flag["flagged_at"].startswith("2026-11-01T09:30")


def test_listing_detail_unknown_id_is_404(seeded_repo: FakeAnalyticsRepository) -> None:
    assert client.get(f"{BASE}/listings/RYD-404").status_code == 404


def test_listing_detail_rejects_invalid_id(empty_repo: FakeAnalyticsRepository) -> None:
    assert client.get(f"{BASE}/listings/bad id!").status_code == 422
    assert "get_listing_detail" not in empty_repo.calls


# ── /meta ─────────────────────────────────────────────────────


def test_meta_empty_db(empty_repo: FakeAnalyticsRepository) -> None:
    resp = client.get(f"{BASE}/meta")
    assert resp.status_code == 200
    assert resp.json() == {"districts": [], "property_types": [], "undervalued_threshold_pct": 20.0}


def test_meta_threshold_follows_the_setting(empty_repo: FakeAnalyticsRepository) -> None:
    from unittest.mock import patch as _patch

    with _patch("src.api.routes.analytics.get_settings", return_value=type("S", (), {"undervalued_discount": 25.0})()):
        assert client.get(f"{BASE}/meta").json()["undervalued_threshold_pct"] == 25.0


def test_meta_seeded(seeded_repo: FakeAnalyticsRepository) -> None:
    data = client.get(f"{BASE}/meta").json()
    assert [d["district"] for d in data["districts"]] == ["KAFD", "Olaya"]
    assert data["property_types"] == [
        {"property_type": "office", "listing_count": 1},
        {"property_type": "villa", "listing_count": 2},
    ]


# ── /districts ────────────────────────────────────────────────


def test_districts_empty_db(empty_repo: FakeAnalyticsRepository) -> None:
    resp = client.get(f"{BASE}/districts")
    assert resp.status_code == 200
    assert resp.json() == {"districts": []}


def test_districts_seeded(seeded_repo: FakeAnalyticsRepository) -> None:
    data = client.get(f"{BASE}/districts").json()
    assert [d["district"] for d in data["districts"]] == ["KAFD", "Olaya"]


# ── error mapping & CORS ──────────────────────────────────────


def test_data_layer_error_maps_to_503() -> None:
    class BrokenRepo(FakeAnalyticsRepository):
        async def get_kpis(self, is_mock: bool | None = False) -> dict[str, Any]:
            raise DataLayerError("pool not initialized")

    app.dependency_overrides[get_analytics_repository] = lambda: BrokenRepo(seeded=False)
    try:
        resp = client.get(f"{BASE}/kpis")
    finally:
        app.dependency_overrides.clear()
    assert resp.status_code == 503
    assert resp.json()["detail"] == "Analytics data store is unavailable"


def test_cors_allows_default_dashboard_origin(empty_repo: FakeAnalyticsRepository) -> None:
    resp = client.get(f"{BASE}/kpis", headers={"Origin": "http://localhost:5173"})
    assert resp.headers.get("access-control-allow-origin") == "http://localhost:5173"


# ── data_mode ─────────────────────────────────────────────────

DATA_MODE_ENDPOINTS = [
    ("/kpis", "get_kpis"),
    ("/heatmap", "get_price_heatmap"),
    ("/price-history", "get_price_history"),
    ("/price-history?group_by=district", "get_grouped_price_history"),
    ("/listings", "get_scored_listings"),
    ("/listings/RYD-1", "get_listing_detail"),
    ("/meta", "get_meta"),
    ("/districts", "get_districts"),
]


@pytest.mark.parametrize(("path", "method"), DATA_MODE_ENDPOINTS)
@pytest.mark.parametrize(("mode", "expected"), [(None, False), ("live", False), ("demo", True), ("all", None)])
def test_every_endpoint_maps_data_mode_to_is_mock(
    seeded_repo: FakeAnalyticsRepository, path: str, method: str, mode: str | None, expected: bool | None
) -> None:
    sep = "&" if "?" in path else "?"
    url = f"{BASE}{path}" + (f"{sep}data_mode={mode}" if mode else "")
    client.get(url)
    assert seeded_repo.calls[method]["is_mock"] is expected


@pytest.mark.parametrize("path", [p for p, _ in DATA_MODE_ENDPOINTS])
def test_invalid_data_mode_is_422(empty_repo: FakeAnalyticsRepository, path: str) -> None:
    sep = "&" if "?" in path else "?"
    assert client.get(f"{BASE}{path}{sep}data_mode=mock").status_code == 422
