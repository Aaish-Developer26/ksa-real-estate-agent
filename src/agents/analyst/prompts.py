"""Prompt for the Analyst Agent's optional commentary (6E.3e).

The analyst decides nothing with the LLM: benchmarks and undervalued
listings are computed in code. When ``ANALYST_COMMENTARY`` is on, the LLM
may write a short commentary on those results; the report never uses it.
"""

from __future__ import annotations

import json
from typing import Any

COMMENTARY_SYSTEM_PROMPT: str = """You write a short, neutral commentary on a
Riyadh real estate valuation that has already been computed.

Rules:
- At most 3 sentences, plain text, no lists.
- Use only the facts given; never add numbers, districts or listings.
- Do not recommend buying; the figures come from search-result snippets."""


def build_commentary_prompt(facts: dict[str, Any]) -> list[dict[str, str]]:
    """Messages for the optional commentary call.

    Args:
        facts: The computed valuation (benchmarks with listing counts,
            threshold, undervalued listing ids).

    Returns:
        Messages array for the LiteLLM call.
    """
    return [
        {"role": "system", "content": COMMENTARY_SYSTEM_PROMPT},
        {"role": "user", "content": json.dumps(facts, ensure_ascii=False, sort_keys=True)},
    ]
