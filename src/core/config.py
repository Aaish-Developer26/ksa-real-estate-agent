"""Loads and validates application configuration from environment variables."""

from __future__ import annotations

import os
from functools import lru_cache
from typing import Literal, NamedTuple

from pydantic import (
    AliasChoices,
    Field,
    SecretStr,
    ValidationError,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict

from src.core.exceptions import ConfigurationError
from src.core.logging_setup import get_logger

logger = get_logger(__name__)


class ProviderKey(NamedTuple):
    """Settings field holding a provider's key and the env var LiteLLM reads."""

    field: str
    env_var: str


# LiteLLM provider prefix (``openai/gpt-6-luna``) → key it needs.
PROVIDER_KEYS: dict[str, ProviderKey] = {
    "openai": ProviderKey("openai_api_key", "OPENAI_API_KEY"),
    "groq": ProviderKey("groq_api_key", "GROQ_API_KEY"),
    "gemini": ProviderKey("gemini_api_key", "GEMINI_API_KEY"),
}

# Bare OpenAI model names LiteLLM routes to OpenAI without a prefix.
_BARE_OPENAI_PREFIXES = ("gpt-", "o1", "o3", "o4", "chatgpt-")

BRAVE_KEY_ENV_VAR = "BRAVE_SEARCH_API_KEY"


class Settings(BaseSettings):
    """Application configuration loaded from environment variables and ``.env``.

    Every secret is a ``SecretStr`` (masked in repr/logs), and validation
    errors never echo input values (``hide_input_in_errors``).

    Attributes:
        litellm_model: Active LiteLLM model (default ``openai/gpt-6-luna``).
        llm_reasoning_effort: ``reasoning_effort`` sent to OpenAI reasoning
            models (gpt-5.x, gpt-6.x, o-series) only; ``"none"`` disables
            reasoning so function tools work in Chat Completions.
        openai_api_key: OpenAI key (required when the model is ``openai/…``).
        groq_api_key: Groq key (required when the model is ``groq/…``).
        gemini_api_key: Gemini key (``GEMINI_API_KEY``, or legacy ``GOOGLE_API_KEY``).
        langsmith_api_key: Optional LangSmith key for tracing.
        langsmith_project: LangSmith project name for trace grouping.
        langchain_tracing_v2: Whether LangChain v2 tracing is enabled.
        brave_search_api_key: Brave Search key (required for live runs).
        postgres_url: Full Postgres connection URL, including credentials.
        postgres_user: Postgres username.
        postgres_password: Postgres password.
        postgres_db: Postgres database name.
        redis_url: Redis connection URL for Celery broker/backend and cache.
        app_env: Deployment environment (no longer selects demo vs live data).
        log_level: Minimum log level for the structured JSON logger.
        cors_origins: Comma-separated browser origins allowed by CORS.
        run_max_districts: Maximum districts accepted by POST /api/v1/runs.
        run_max_listings_per_district: Maximum listings per district accepted
            by POST /api/v1/runs.
        max_search_queries_per_district: Live sourcing query budget per
            district (search API calls); sourcing stops earlier once the
            district has enough usable listings.
        min_area_sqm: Smallest plausible listing area (m²); smaller areas
            are dropped as ``implausible_area``.
        max_area_sqm: Largest plausible listing area (m²).
        min_price_per_sqm: Lowest plausible price per m² (SAR); lower values
            (e.g. a yearly rent read as a sale price) are dropped as
            ``implausible_price_per_sqm``.
        max_price_per_sqm: Highest plausible price per m² (SAR).
        outlier_min_district_listings: Valid listings a district needs in a
            run before its price/m² outliers are flagged.
        outlier_robust_z: Robust z-score (median/MAD) above which a listing's
            price/m² is flagged as an outlier (flagged, not dropped).
            Also the number of non-outlier listings a district needs for a
            price benchmark (valuation, 6E.3e).
        undervalued_discount: Discount vs the district benchmark (percent,
            e.g. 20 = 20% below the median) at or above which a listing is
            undervalued. Decided in code, never by the LLM.
        analyst_commentary: Let the analyst LLM write a short commentary
            from the computed numbers (one call, fact-checked, shown in its
            own report section). On by default.
    """

    # LLM Configuration — keys are optional; the active provider's is validated below.
    litellm_model: str = "openai/gpt-6-luna"
    llm_reasoning_effort: str = "none"
    openai_api_key: SecretStr | None = None
    groq_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = Field(
        default=None, validation_alias=AliasChoices("gemini_api_key", "google_api_key")
    )

    # Observability
    langsmith_api_key: SecretStr | None = None
    langsmith_project: str = "riyadh-re-agent"
    langchain_tracing_v2: bool = True

    # Search (needed by live runs only)
    brave_search_api_key: SecretStr | None = None

    # Database
    postgres_url: SecretStr
    postgres_user: str
    postgres_password: SecretStr
    postgres_db: str

    # Cache & Queue
    redis_url: str = "redis://redis:6379/0"

    # Application
    app_env: Literal["development", "staging", "production"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "DEBUG"

    # API
    cors_origins: str = "http://localhost:5173"
    run_max_districts: int = 8
    run_max_listings_per_district: int = 50
    max_search_queries_per_district: int = Field(default=8, ge=1, le=8)

    # Data sanity (cleaning). Defaults come from Riyadh data: valid listings
    # span 81-883 m² and ~2,600-31,000 SAR/m² (demo up to 41,300).
    min_area_sqm: float = Field(default=20.0, gt=0)
    max_area_sqm: float = Field(default=50_000.0, gt=0)
    min_price_per_sqm: float = Field(default=500.0, gt=0)
    max_price_per_sqm: float = Field(default=60_000.0, gt=0)
    outlier_min_district_listings: int = Field(default=5, ge=3)
    outlier_robust_z: float = Field(default=3.5, gt=0)

    # Valuation (analyst, report and analytics API share these).
    undervalued_discount: float = Field(default=20.0, gt=0, lt=100)
    analyst_commentary: bool = True

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        hide_input_in_errors=True,
        populate_by_name=True,
    )

    @property
    def cors_origin_list(self) -> list[str]:
        """Return ``cors_origins`` split into a clean list of origins.

        Returns:
            Non-empty, whitespace-stripped origins in declaration order.
        """
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def llm_provider(self) -> str | None:
        """Provider of the active model, from its LiteLLM prefix.

        Returns:
            e.g. "openai", "groq", "gemini"; None if it cannot be inferred.
        """
        model = self.litellm_model.strip().lower()
        if "/" in model:
            return model.split("/", 1)[0]
        return "openai" if model.startswith(_BARE_OPENAI_PREFIXES) else None

    @field_validator(
        "openai_api_key", "groq_api_key", "gemini_api_key", "langsmith_api_key", "brave_search_api_key",
        mode="before",
    )
    @classmethod
    def _blank_key_is_missing(cls, value: object) -> object:
        """Treat empty values (e.g. ``KEY=`` or compose's ``${KEY}`` when unset) as not set.

        Args:
            value: Raw input for a key field.

        Returns:
            None for blank strings, otherwise the value unchanged.
        """
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @model_validator(mode="after")
    def _check_sanity_ranges(self) -> Settings:
        """Each plausibility range must have min < max.

        Returns:
            The validated settings.

        Raises:
            ValueError: Naming the inconsistent setting pair.
        """
        if self.min_area_sqm >= self.max_area_sqm:
            raise ValueError("MIN_AREA_SQM must be smaller than MAX_AREA_SQM")
        if self.min_price_per_sqm >= self.max_price_per_sqm:
            raise ValueError("MIN_PRICE_PER_SQM must be smaller than MAX_PRICE_PER_SQM")
        return self

    @model_validator(mode="after")
    def _require_active_provider_key(self) -> Settings:
        """Fail fast when the active model's provider key is missing.

        Returns:
            The validated settings.

        Raises:
            ValueError: Naming the missing environment variable (never a value).
        """
        required = PROVIDER_KEYS.get(self.llm_provider or "")
        if required is not None and getattr(self, required.field) is None:
            raise ValueError(
                f"LITELLM_MODEL '{self.litellm_model}' uses provider '{self.llm_provider}', "
                f"but {required.env_var} is not set"
            )
        return self

    def missing_for_live_runs(self) -> list[str]:
        """Environment variables a live (non-mock) run needs but lacks.

        Returns:
            Missing variable names; empty when live runs can proceed.
        """
        return [] if self.brave_search_api_key is not None else [BRAVE_KEY_ENV_VAR]

    def export_provider_keys(self) -> list[str]:
        """Expose configured provider keys to LiteLLM, which reads ``os.environ``.

        Keys loaded only from ``.env`` would otherwise never reach LiteLLM.
        Existing environment variables are left untouched.

        Returns:
            Names of the variables that were exported.
        """
        exported = []
        for provider in PROVIDER_KEYS.values():
            secret: SecretStr | None = getattr(self, provider.field)
            if secret is not None and provider.env_var not in os.environ:
                os.environ[provider.env_var] = secret.get_secret_value()
                exported.append(provider.env_var)
        return exported


def _describe_errors(exc: ValidationError) -> str:
    """Summarise validation errors by field and message, without input values.

    Args:
        exc: The pydantic validation error.

    Returns:
        A single-line description such as ``postgres_url: Field required``.
    """
    parts = []
    for error in exc.errors(include_input=False, include_url=False, include_context=False):
        location = ".".join(str(part) for part in error["loc"]) or "settings"
        parts.append(f"{location}: {error['msg'].removeprefix('Value error, ')}")
    return "; ".join(parts)


def load_settings() -> Settings:
    """Construct and validate settings, raising a value-free error on failure.

    Returns:
        Validated settings.

    Raises:
        ConfigurationError: Describing which settings are invalid; secret
            values never appear in the message.
    """
    try:
        return Settings()  # type: ignore[call-arg]
    except ValidationError as exc:
        raise ConfigurationError(f"Invalid configuration — {_describe_errors(exc)}") from None


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the cached application settings singleton.

    Returns:
        The process-wide ``Settings`` instance, constructed once from
        environment variables and the ``.env`` file.

    Raises:
        ConfigurationError: If configuration is invalid (see ``load_settings``).
    """
    settings = load_settings()
    exported = settings.export_provider_keys()
    logger.info(
        "Configuration loaded: app_env=%s log_level=%s litellm_model=%s "
        "langsmith_project=%s exported_keys=%s",
        settings.app_env,
        settings.log_level,
        settings.litellm_model,
        settings.langsmith_project,
        ",".join(exported) or "none",
    )
    return settings


get_settings()
