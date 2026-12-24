"""LiteLLM is configured so agent sampling params never break models like gpt-5 / gpt-6."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import litellm
import pytest
from litellm.utils import get_optional_params

import src.agents  # noqa: F401  (importing the package configures LiteLLM)
from src.core import llm

TOOLS = [{"type": "function", "function": {"name": "f", "parameters": {"type": "object", "properties": {}}}}]


def test_importing_agents_enables_drop_params() -> None:
    assert litellm.drop_params is True


@pytest.mark.parametrize(
    "params",
    [
        {"temperature": 0.1},  # cleaning
        {"temperature": 0.0, "tools": TOOLS, "tool_choice": "auto"},  # analyst / sourcing tool loop
        {"temperature": 0.2, "max_tokens": 300},  # risk narrative
    ],
)
def test_gpt5_accepts_agent_params(params: dict[str, object]) -> None:
    sent = get_optional_params(model="gpt-5", custom_llm_provider="openai", **params)
    assert "temperature" not in sent  # gpt-5 only allows the default; dropped, not rejected
    if "tools" in params:
        assert sent["tools"] == TOOLS and sent["tool_choice"] == "auto"
    if "max_tokens" in params:
        assert sent["max_completion_tokens"] == 300


def test_models_that_support_temperature_still_receive_it() -> None:
    sent = get_optional_params(model="gpt-4o-mini", custom_llm_provider="openai", temperature=0.1)
    assert sent["temperature"] == 0.1


# ── Reasoning-model parameter building (src/core/llm.py) ──────────────────────

MESSAGES = [{"role": "user", "content": "hi"}]


@pytest.mark.parametrize(
    ("model", "expected"),
    [
        ("openai/gpt-6-luna", True),
        ("gpt-6-luna", True),
        ("openai/gpt-5", True),
        ("openai/gpt-5.1", True),
        ("gpt-5-mini", True),
        ("openai/o3-mini", True),
        ("o1", True),
        ("openai/gpt-4o-mini", False),
        ("gpt-4.1", False),
        ("openai/gpt-oss-120b", False),
        ("groq/llama-3.1-70b-versatile", False),
        ("groq/openai/gpt-oss-120b", False),
        ("azure/gpt-5", False),
    ],
)
def test_is_openai_reasoning_model(model: str, expected: bool) -> None:
    assert llm.is_openai_reasoning_model(model) is expected


def test_gpt6_luna_params_with_tools() -> None:
    built = llm.build_completion_params(
        model="openai/gpt-6-luna", reasoning_effort="none",
        messages=MESSAGES, tools=TOOLS, tool_choice="auto", temperature=0.1,
    )
    assert "temperature" not in built
    assert built["reasoning_effort"] == "none"
    assert built["tools"] == TOOLS and built["tool_choice"] == "auto"
    assert built["messages"] == MESSAGES and built["model"] == "openai/gpt-6-luna"
    assert "reasoning_effort" in built["allowed_openai_params"]


def test_gpt6_luna_max_tokens_becomes_max_completion_tokens() -> None:
    built = llm.build_completion_params(
        model="openai/gpt-6-luna", reasoning_effort="low",
        messages=MESSAGES, temperature=0.2, max_tokens=300,
    )
    assert "max_tokens" not in built and built["max_completion_tokens"] == 300
    assert built["reasoning_effort"] == "low"


def test_gpt6_luna_reasoning_effort_survives_drop_params() -> None:
    """LiteLLM does not know gpt-6-luna; drop_params must not strip the fix."""
    built = llm.build_completion_params(
        model="gpt-6-luna", reasoning_effort="none",
        tools=TOOLS, tool_choice="auto", temperature=0.1, max_tokens=300,
    )
    built.pop("model")
    sent = get_optional_params(model="gpt-6-luna", custom_llm_provider="openai", **built)
    assert sent["reasoning_effort"] == "none"
    assert "temperature" not in sent
    assert sent["max_completion_tokens"] == 300 and "max_tokens" not in sent


def test_gpt4o_mini_params_unchanged() -> None:
    params = {"messages": MESSAGES, "tools": TOOLS, "tool_choice": "auto", "temperature": 0.1}
    built = llm.build_completion_params(model="openai/gpt-4o-mini", reasoning_effort="none", **params)
    assert built == {"model": "openai/gpt-4o-mini", **params}


def test_groq_params_unchanged() -> None:
    params = {"messages": MESSAGES, "temperature": 0.2, "max_tokens": 300}
    model = "groq/llama-3.1-70b-versatile"
    built = llm.build_completion_params(model=model, reasoning_effort="none", **params)
    assert built == {"model": model, **params}


def test_acompletion_sends_built_params_to_litellm() -> None:
    with patch("litellm.acompletion", new=AsyncMock(return_value="resp")) as mocked:
        result = asyncio.run(
            llm.acompletion(model="openai/gpt-6-luna", messages=MESSAGES, tools=TOOLS, temperature=0.0)
        )
    assert result == "resp"
    sent = mocked.await_args.kwargs
    assert sent["reasoning_effort"] == llm.get_settings().llm_reasoning_effort == "none"
    assert "temperature" not in sent and sent["tools"] == TOOLS


def test_configure_litellm_logs_model_and_effort_without_keys() -> None:
    settings = MagicMock(litellm_model="openai/gpt-6-luna", llm_reasoning_effort="none")
    with patch.object(llm, "get_settings", return_value=settings), patch.object(llm.logger, "info") as info:
        llm.configure_litellm()
    info.assert_called_once()
    rendered = info.call_args.args[0] % info.call_args.args[1:]
    assert "model=openai/gpt-6-luna" in rendered and "reasoning_effort=none" in rendered
    assert "key" not in rendered.lower()
    assert litellm.drop_params is True
