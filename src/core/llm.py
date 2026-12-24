"""Process-wide LiteLLM configuration and the single entry point for LLM calls."""

from __future__ import annotations

import re
from typing import Any

import litellm

from src.core.config import get_settings
from src.core.logging_setup import get_logger

logger = get_logger(__name__)

# gpt-5 / gpt-5.1 / gpt-5-mini / gpt-6-luna / o1 / o3-mini / o4-mini …
# but not gpt-4o, gpt-4.1 or gpt-oss.
_OPENAI_REASONING_MODEL = re.compile(r"^(gpt-[56]|o\d+)([.\-]|$)")


def is_openai_reasoning_model(model: str) -> bool:
    """Return whether ``model`` is an OpenAI reasoning model.

    These models reject a custom ``temperature`` and, in Chat Completions,
    reject function tools unless ``reasoning_effort`` is set explicitly.

    Args:
        model: LiteLLM model string, e.g. ``openai/gpt-6-luna`` or ``gpt-5``.

    Returns:
        True for OpenAI gpt-5.x, gpt-6.x and o-series models; False for every
        other model and every non-OpenAI provider prefix.
    """
    name = model.strip().lower()
    if "/" in name:
        provider, name = name.split("/", 1)
        if provider != "openai":
            return False
    return bool(_OPENAI_REASONING_MODEL.match(name))


def build_completion_params(
    *, model: str, reasoning_effort: str, **params: Any
) -> dict[str, Any]:
    """Build the kwargs sent to ``litellm.acompletion`` for ``model``.

    For OpenAI reasoning models: ``temperature`` is omitted, ``max_tokens``
    becomes ``max_completion_tokens``, and ``reasoning_effort`` is always sent.
    It is listed in ``allowed_openai_params`` so that ``drop_params`` cannot
    strip it for models LiteLLM does not know yet. Other models get ``params``
    unchanged.

    Args:
        model: LiteLLM model string.
        reasoning_effort: Value sent to reasoning models (e.g. ``"none"``).
        **params: The caller's completion kwargs (messages, tools, …).

    Returns:
        A new dict of completion kwargs, including ``model``.
    """
    built: dict[str, Any] = {"model": model, **params}
    if not is_openai_reasoning_model(model):
        return built
    built.pop("temperature", None)
    if "max_tokens" in built:
        max_tokens = built.pop("max_tokens")
        built.setdefault("max_completion_tokens", max_tokens)
    built["reasoning_effort"] = reasoning_effort
    allowed = list(built.get("allowed_openai_params") or [])
    for name in ("reasoning_effort", "max_completion_tokens"):
        if name in built and name not in allowed:
            allowed.append(name)
    built["allowed_openai_params"] = allowed
    return built


async def acompletion(*, model: str, **params: Any) -> Any:
    """Call ``litellm.acompletion`` with model-compatible parameters.

    Every agent LLM call goes through here.

    Args:
        model: LiteLLM model string.
        **params: Completion kwargs (messages, tools, temperature, …).

    Returns:
        The LiteLLM ``ModelResponse``.
    """
    kwargs = build_completion_params(
        model=model,
        reasoning_effort=get_settings().llm_reasoning_effort,
        **params,
    )
    # One line per call, so a run's LLM usage can be counted from the logs.
    logger.info("LLM call: model=%s tools=%s", model, "tools" in params, extra={"llm_call": True})
    return await litellm.acompletion(**kwargs)


def configure_litellm() -> None:
    """Configure LiteLLM once per process and log the active LLM setup.

    ``drop_params`` stays on as a safety net for other providers' unsupported
    params; reasoning-model compatibility does not depend on it (see
    ``build_completion_params``).
    """
    litellm.drop_params = True
    settings = get_settings()
    model = settings.litellm_model
    effort = (
        settings.llm_reasoning_effort
        if is_openai_reasoning_model(model)
        else "not sent"
    )
    logger.info(
        "LLM configured: model=%s reasoning_effort=%s drop_params=True",
        model,
        effort,
    )
