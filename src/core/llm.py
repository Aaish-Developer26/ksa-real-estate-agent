"""Process-wide LiteLLM configuration shared by every agent."""

from __future__ import annotations

import litellm

from src.core.logging_setup import get_logger

logger = get_logger(__name__)


def configure_litellm() -> None:
    """Make agent calls portable across models.

    Agents pass tuned sampling params (e.g. ``temperature=0.1``). Some models
    reject them — gpt-5 only accepts temperature=1 — so LiteLLM drops params
    the active model does not support instead of raising
    ``UnsupportedParamsError``. Supported params are still sent unchanged.
    """
    litellm.drop_params = True
    logger.debug("LiteLLM configured", extra={"drop_params": True})
