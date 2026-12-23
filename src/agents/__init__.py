"""Package initializer.

Configures LiteLLM before any agent module issues an LLM call.
"""

from src.core.llm import configure_litellm

configure_litellm()
