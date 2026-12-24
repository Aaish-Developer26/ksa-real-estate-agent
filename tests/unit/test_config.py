"""Unit tests for Settings: optional keys, active-provider validation, no secret leakage."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.core.config import PROVIDER_KEYS, Settings, load_settings
from src.core.exceptions import ConfigurationError

SENTINEL = "sk-SENTINEL-must-never-appear"
BASE_ENV = {
    "POSTGRES_URL": f"postgresql://u:{SENTINEL}@db:5432/x",
    "POSTGRES_USER": "u",
    "POSTGRES_PASSWORD": SENTINEL,
    "POSTGRES_DB": "x",
}
KEY_VARS = ["OPENAI_API_KEY", "GROQ_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "BRAVE_SEARCH_API_KEY",
            "LANGSMITH_API_KEY", "LITELLM_MODEL", *BASE_ENV]


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> pytest.MonkeyPatch:
    """Isolated environment: no .env file (cwd = empty tmp dir) and no key variables."""
    monkeypatch.chdir(tmp_path)
    for name in KEY_VARS:
        monkeypatch.delenv(name, raising=False)
    for name, value in BASE_ENV.items():
        monkeypatch.setenv(name, value)
    return monkeypatch


def test_every_provider_key_is_optional_for_a_provider_without_keys(env: pytest.MonkeyPatch) -> None:
    env.setenv("LITELLM_MODEL", "ollama/llama3.1")
    settings = load_settings()
    assert settings.openai_api_key is None and settings.groq_api_key is None
    assert settings.gemini_api_key is None and settings.brave_search_api_key is None
    assert settings.langsmith_api_key is None


@pytest.mark.parametrize(
    ("model", "env_var"),
    [("openai/gpt-4o-mini", "OPENAI_API_KEY"), ("gpt-4o", "OPENAI_API_KEY"),
     ("groq/llama-3.3-70b-versatile", "GROQ_API_KEY"), ("gemini/gemini-1.5-flash", "GEMINI_API_KEY")],
)
def test_missing_active_provider_key_fails_with_variable_name_only(
    env: pytest.MonkeyPatch, model: str, env_var: str
) -> None:
    env.setenv("LITELLM_MODEL", model)
    other = next(p.env_var for p in PROVIDER_KEYS.values() if p.env_var != env_var)
    env.setenv(other, SENTINEL)  # a configured but inactive provider
    with pytest.raises(ConfigurationError) as excinfo:
        load_settings()
    message = str(excinfo.value)
    assert env_var in message
    assert SENTINEL not in message
    assert excinfo.value.__cause__ is None and excinfo.value.__suppress_context__  # no chained pydantic error


def test_active_provider_key_present_passes(env: pytest.MonkeyPatch) -> None:
    env.setenv("LITELLM_MODEL", "groq/llama-3.3-70b-versatile")
    env.setenv("GROQ_API_KEY", SENTINEL)
    settings = load_settings()
    assert settings.llm_provider == "groq"
    assert settings.groq_api_key is not None and settings.groq_api_key.get_secret_value() == SENTINEL


def test_legacy_google_api_key_fills_gemini_key(env: pytest.MonkeyPatch) -> None:
    env.setenv("LITELLM_MODEL", "gemini/gemini-1.5-flash")
    env.setenv("GOOGLE_API_KEY", SENTINEL)
    assert load_settings().gemini_api_key is not None


def test_other_validation_errors_never_echo_input_values(env: pytest.MonkeyPatch) -> None:
    env.setenv("LITELLM_MODEL", "openai/gpt-4o-mini")
    env.setenv("OPENAI_API_KEY", SENTINEL)
    env.delenv("POSTGRES_URL")
    env.setenv("RUN_MAX_DISTRICTS", "not-a-number")
    with pytest.raises(ConfigurationError) as excinfo:
        load_settings()
    message = str(excinfo.value)
    assert "postgres_url: Field required" in message
    assert "run_max_districts" in message
    assert SENTINEL not in message and "not-a-number" not in message


def test_secrets_are_masked_in_repr(env: pytest.MonkeyPatch) -> None:
    env.setenv("LITELLM_MODEL", "openai/gpt-4o-mini")
    env.setenv("OPENAI_API_KEY", SENTINEL)
    settings = load_settings()
    assert SENTINEL not in repr(settings) and SENTINEL not in str(settings.model_dump())


def test_live_runs_require_the_brave_key(env: pytest.MonkeyPatch) -> None:
    env.setenv("LITELLM_MODEL", "ollama/llama3.1")
    assert load_settings().missing_for_live_runs() == ["BRAVE_SEARCH_API_KEY"]
    env.setenv("BRAVE_SEARCH_API_KEY", SENTINEL)
    assert load_settings().missing_for_live_runs() == []


def test_export_provider_keys_reaches_litellm_env_without_overriding(env: pytest.MonkeyPatch) -> None:
    settings = Settings(
        litellm_model="openai/gpt-4o-mini", openai_api_key=SENTINEL, groq_api_key="from-settings",  # type: ignore[arg-type]
    )
    env.setenv("GROQ_API_KEY", "already-in-env")
    exported = settings.export_provider_keys()
    import os

    assert exported == ["OPENAI_API_KEY"]
    assert os.environ["OPENAI_API_KEY"] == SENTINEL
    assert os.environ["GROQ_API_KEY"] == "already-in-env"


def test_blank_keys_count_as_missing(env: pytest.MonkeyPatch) -> None:
    env.setenv("LITELLM_MODEL", "openai/gpt-4o-mini")
    env.setenv("OPENAI_API_KEY", "   ")
    env.setenv("BRAVE_SEARCH_API_KEY", "")
    with pytest.raises(ConfigurationError, match="OPENAI_API_KEY is not set"):
        load_settings()
    env.setenv("OPENAI_API_KEY", SENTINEL)
    assert load_settings().missing_for_live_runs() == ["BRAVE_SEARCH_API_KEY"]
