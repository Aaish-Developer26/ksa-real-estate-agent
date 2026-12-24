"""Unit tests for FastAPI endpoints using TestClient.

All external dependencies (database, Redis, Celery) are mocked.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient

from src.api.main import app
from src.api.schemas import AnalysisRequest

client = TestClient(app, raise_server_exceptions=False)


def test_root_endpoint_returns_200() -> None:
    resp = client.get("/")
    assert resp.status_code == 200
    assert "service" in resp.json()


def test_health_endpoint_structure() -> None:
    with (
        patch(
            "src.core.database.health_check",
            new=AsyncMock(return_value={"status": "healthy", "version": "16.0"}),
        ),
        patch("redis.Redis.from_url") as mock_from_url,
    ):
        mock_redis_client = MagicMock()
        mock_redis_client.ping.return_value = True
        mock_from_url.return_value = mock_redis_client

        resp = client.get("/health")

    assert resp.status_code == 200
    data = resp.json()
    assert "status" in data
    assert "database" in data
    assert "redis" in data


def test_submit_analysis_returns_202() -> None:
    with patch("src.workers.tasks.run_analysis_pipeline.apply_async") as mock_apply_async:
        mock_apply_async.return_value = MagicMock()
        resp = client.post(
            "/analyze",
            json={
                "districts": ["Olaya"],
                "max_listings_per_district": 10,
                "use_mock_data": True,
            },
        )

    assert resp.status_code == 202
    data = resp.json()
    assert "run_id" in data
    assert data["status"] == "queued"
    assert "status_url" in data


def test_submit_analysis_invalid_empty_districts() -> None:
    resp = client.post("/analyze", json={"districts": []})
    assert resp.status_code == 422


def test_get_analysis_status_queued() -> None:
    mock_result = MagicMock(state="PENDING", result=None)
    with patch(
        "src.workers.celery_app.celery_app.AsyncResult", return_value=mock_result
    ):
        resp = client.get("/analyze/test-run-123")

    assert resp.status_code == 200
    assert resp.json()["status"] == "queued"


def test_get_listings_invalid_district() -> None:
    resp = client.get("/listings/InvalidDistrict")
    assert resp.status_code == 400


def test_get_listings_valid_district_no_data() -> None:
    with patch(
        "src.mcp_servers.postgres_server.repository.ListingRepository.get_listings_by_district",
        new=AsyncMock(return_value=[]),
    ):
        resp = client.get("/listings/Olaya")

    assert resp.status_code == 404


def test_api_schemas_analysis_request_defaults() -> None:
    req = AnalysisRequest()
    assert len(req.districts) > 0
    assert req.use_mock_data is True
    assert req.max_listings_per_district == 10
