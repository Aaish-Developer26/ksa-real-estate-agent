"""Shared request logging and domain-error → HTTP mapping for API routers."""

from __future__ import annotations

import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from fastapi import HTTPException, status

from src.core.exceptions import (
    DataLayerError,
    InvalidQueryError,
    ResourceNotFoundError,
    TaskQueueError,
)


@contextmanager
def endpoint_scope(
    logger: logging.Logger,
    endpoint: str,
    query_params: dict[str, Any],
    unavailable_detail: str = "Data store is unavailable",
) -> Iterator[None]:
    """Log a request and translate domain errors to HTTP errors.

    Args:
        logger: The router's logger.
        endpoint: Endpoint name for structured logs.
        query_params: Validated parameters for structured logs.
        unavailable_detail: 503 detail returned for ``DataLayerError``.

    Yields:
        None. The handler body runs inside the scope.

    Raises:
        HTTPException: 400 for ``InvalidQueryError``, 404 for
            ``ResourceNotFoundError``, 503 for ``DataLayerError`` and
            ``TaskQueueError``, 500 for anything unexpected.
    """
    started = time.perf_counter()
    log_extra: dict[str, Any] = {"endpoint": endpoint, "query_params": query_params}
    logger.info("API request received", extra=log_extra)
    try:
        yield
    except InvalidQueryError as exc:
        logger.warning("API request rejected", extra={**log_extra, "reason": exc.message})
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=exc.message) from exc
    except ResourceNotFoundError as exc:
        logger.info("API resource not found", extra={**log_extra, "reason": exc.message})
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=exc.message) from exc
    except TaskQueueError as exc:
        logger.error("Task queue unavailable", exc_info=True, extra=log_extra)
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=exc.message) from exc
    except DataLayerError as exc:
        logger.error("API data layer failure", exc_info=True, extra=log_extra)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=unavailable_detail,
        ) from exc
    except Exception as exc:
        logger.error("Unexpected API failure", exc_info=True, extra=log_extra)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal error",
        ) from exc
    duration_ms = round((time.perf_counter() - started) * 1000, 2)
    logger.info("API request served", extra={**log_extra, "duration_ms": duration_ms})
