"""FastAPI dependency providers.

Routers depend on these functions rather than constructing repositories
inline, so tests can swap implementations via ``app.dependency_overrides``.
"""

from __future__ import annotations

from src.mcp_servers.postgres_server.analytics_repository import AnalyticsRepository
from src.mcp_servers.postgres_server.run_repository import (
    RunEventRepository,
    RunRepository,
)


def get_analytics_repository() -> AnalyticsRepository:
    """Provide the analytics repository for a request.

    Returns:
        A stateless ``AnalyticsRepository`` backed by the shared asyncpg pool.
    """
    return AnalyticsRepository()


def get_run_repository() -> RunRepository:
    """Provide the run repository for a request.

    Returns:
        A stateless ``RunRepository`` backed by the shared asyncpg pool.
    """
    return RunRepository()


def get_run_event_repository() -> RunEventRepository:
    """Provide the run event repository for a request.

    Returns:
        A stateless ``RunEventRepository`` backed by the shared asyncpg pool.
    """
    return RunEventRepository()
