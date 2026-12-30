"""Analyst commentary: an LLM paragraph written only from computed numbers.

The valuation is done in code (``quant_tools``). The LLM gets only the
aggregate facts below — no listing ids, so it cannot select listings — and
its text is checked before it is used: every number must be one of the facts,
no listing id may appear, and only districts in the facts may be named.
A commentary that fails the check (or the call) is dropped, never repaired.
"""

from __future__ import annotations

import re
from typing import Any

from src.agents.analyst.prompts import build_commentary_prompt
from src.core import llm
from src.core.districts import display_name, mentioned_districts
from src.core.logging_setup import get_logger
from src.core.state import CleanedListing
from src.tools.quant_tools import DistrictBenchmark

logger = get_logger(__name__)

_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
_LISTING_ID = re.compile(r"\b[A-Z]{2,}-\d{3,}\b")


def build_facts(
    benchmarks: dict[str, DistrictBenchmark],
    undervalued: list[str],
    listings: list[CleanedListing],
    districts: list[str],
    threshold_pct: float,
) -> dict[str, Any]:
    """The only facts the commentary may use (aggregates, no listing ids).

    Args:
        benchmarks: District → benchmark.
        undervalued: Undervalued listing ids (only counted here).
        listings: The run's cleaned listings.
        districts: The run's selected districts.
        threshold_pct: ``UNDERVALUED_DISCOUNT``.

    Returns:
        JSON-ready facts, sorted by district.
    """
    picked = set(undervalued)
    rows = []
    for district, benchmark in sorted(benchmarks.items()):
        in_run = [item for item in listings if item.district == district]
        rows.append({
            "district": display_name(district),
            "benchmark_median_sar_per_sqm": round(benchmark.median_price_per_sqm),
            "listings_in_benchmark": benchmark.listing_count,
            "listings_in_this_run": len(in_run),
            "undervalued_in_this_run": sum(item.listing_id in picked for item in in_run),
            "price_outliers_in_this_run": sum(item.is_price_outlier for item in in_run),
        })
    without = sorted(set(districts) - set(benchmarks))
    return {
        "districts_with_benchmark": rows,
        "selected_districts_without_benchmark": len(without),
        "listings_in_this_run": len(listings),
        "undervalued_in_this_run": len(picked),
        "undervalued_threshold_pct": threshold_pct,
    }


def allowed_numbers(facts: dict[str, Any]) -> set[float]:
    """Every number that appears in the facts.

    Args:
        facts: Output of :func:`build_facts`.

    Returns:
        The numbers, as floats.
    """
    values: set[float] = set()

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            for child in node.values():
                walk(child)
        elif isinstance(node, list):
            for child in node:
                walk(child)
        elif isinstance(node, (int, float)) and not isinstance(node, bool):
            values.add(float(node))

    walk(facts)
    return values


def grounding_problems(text: str, facts: dict[str, Any], listing_ids: list[str]) -> list[str]:
    """Why a commentary is not grounded in the facts (empty = it is).

    Args:
        text: The LLM commentary.
        facts: Output of :func:`build_facts`.
        listing_ids: The run's listing ids (none may be named).

    Returns:
        Problems found.
    """
    problems: list[str] = []
    allowed = allowed_numbers(facts)
    for token in _NUMBER.findall(text):
        if float(token.replace(",", "")) not in allowed:
            problems.append(f"number not in the facts: {token}")
    if _LISTING_ID.search(text) or any(listing_id in text for listing_id in listing_ids):
        problems.append("names a listing")
    named = {row["district"] for row in facts["districts_with_benchmark"]}
    for district in sorted(mentioned_districts(text)):
        if display_name(district) not in named:
            problems.append(f"names a district without a benchmark: {display_name(district)}")
    return problems


async def write_commentary(facts: dict[str, Any], listing_ids: list[str], model: str, run_id: str) -> str:
    """Ask the LLM for the commentary and keep it only if it is grounded.

    Args:
        facts: Output of :func:`build_facts`.
        listing_ids: The run's listing ids.
        model: LiteLLM model id.
        run_id: For logs.

    Returns:
        The commentary, or "" if the call failed or the text failed the check.
    """
    try:
        response = await llm.acompletion(model=model, messages=build_commentary_prompt(facts), temperature=0.0)
    except Exception:
        logger.warning("Analyst commentary failed — skipped", exc_info=True, extra={"run_id": run_id})
        return ""
    text = " ".join((response.choices[0].message.content or "").split())
    problems = grounding_problems(text, facts, listing_ids)
    if problems:
        logger.warning(
            "Analyst commentary rejected — not grounded in the computed numbers",
            extra={"run_id": run_id, "problems": problems},
        )
        return ""
    return text
