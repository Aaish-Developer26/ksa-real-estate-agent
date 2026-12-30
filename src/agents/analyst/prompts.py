"""Prompt for the Analyst Agent's optional commentary (6E.3e).

The analyst decides nothing with the LLM: benchmarks and undervalued
listings are computed in code. When ``ANALYST_COMMENTARY`` is on (default),
the LLM writes a short commentary from those aggregate numbers only; the
text is fact-checked (``commentary.grounding_problems``) before the report
shows it in its own section.
"""

from __future__ import annotations

import json
from typing import Any

COMMENTARY_SYSTEM_PROMPT: str = """You write a short, neutral commentary on a
Riyadh real estate valuation that has already been computed.

Rules:
- At most 3 sentences, plain text, no lists or headings.
- Use only the facts given. Every number you write must appear in the facts,
  written the same way (digits, thousands commas allowed). Do not compute
  new numbers (no differences, ratios or percentages of your own).
- Name only the districts listed in the facts. Never name or pick a listing.
- Do not recommend buying; the figures come from search-result snippets."""


def build_commentary_prompt(facts: dict[str, Any]) -> list[dict[str, str]]:
    """Messages for the optional commentary call.

    Args:
        facts: Aggregate valuation facts (``commentary.build_facts``):
            benchmarks with listing counts, counts per district, threshold.

    Returns:
        Messages array for the LiteLLM call.
    """
    return [
        {"role": "system", "content": COMMENTARY_SYSTEM_PROMPT},
        {"role": "user", "content": json.dumps(facts, ensure_ascii=False, sort_keys=True)},
    ]
