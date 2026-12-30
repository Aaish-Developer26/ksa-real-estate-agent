"""Phase 6E.3e: one deterministic valuation shared by analyst, report and API."""

from __future__ import annotations

import random
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.agents.analyst.agent import analyst_node, value_run
from src.agents.risk.agent import risk_node
from src.core.config import Settings
from src.core.exceptions import DataLayerError
from src.core.state import AgentState, CleanedListing
from src.graph.report import build_investment_report, opportunity_lines
from src.mcp_servers.postgres_server.analytics_repository import AnalyticsRepository
from src.tools.quant_tools import (
    DistrictBenchmark,
    PricePoint,
    district_benchmarks,
    latest_points,
    undervalued_ids,
    value_listing,
)

AGENT = "src.agents.analyst.agent"
LLM = "src.agents.analyst.commentary.llm.acompletion"
POINTS = f"{AGENT}.AnalyticsRepository.get_latest_price_points"


def point(listing_id: str, ppsqm: float, district: str = "Olaya", outlier: bool = False) -> PricePoint:
    return PricePoint(listing_id=listing_id, district=district, price_per_sqm=ppsqm, is_price_outlier=outlier)


def cleaned(listing_id: str, ppsqm: float, district: str = "Olaya", **extra: Any) -> CleanedListing:
    return CleanedListing(
        listing_id=listing_id, price_sar=ppsqm * 300, area_sqm=300, price_per_sqm=ppsqm, district=district,
        property_type="villa", portal="bayut", price_source="title", area_source="snippet",
        source_url=f"https://www.bayut.sa/en/property/details-{listing_id}.html", **extra,
    )


def settings(**overrides: Any) -> SimpleNamespace:
    values: dict[str, Any] = {
        "outlier_min_district_listings": 5, "undervalued_discount": 20.0,
        "analyst_commentary": False, "litellm_model": "test/model",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


# ── The shared benchmark ──────────────────────────────────────────────


def test_benchmark_is_the_median_of_non_outlier_listings_with_count() -> None:
    points = [point("A", 9_000), point("B", 10_000), point("C", 12_000), point("D", 30_000),
              point("E", 8_000), point("X", 1_000, outlier=True)]
    assert district_benchmarks(points, 5) == {
        "Olaya": DistrictBenchmark(median_price_per_sqm=10_000, listing_count=5)
    }


def test_even_count_median_and_min_listings() -> None:
    points = [point(str(i), v) for i, v in enumerate([8_000, 9_000, 11_000, 12_000, 13_000, 14_000])]
    assert district_benchmarks(points, 5)["Olaya"].median_price_per_sqm == 11_500
    assert district_benchmarks(points, 7) == {}
    # Outliers do not count towards the minimum.
    four_plus_outlier = [*points[:4], point("X", 1, outlier=True)]
    assert district_benchmarks(four_plus_outlier, 5) == {}


def test_latest_points_let_the_run_replace_stored_snapshots() -> None:
    merged = latest_points([point("A", 5_000), point("B", 6_000)], [point("A", 7_000)])
    assert [(p.listing_id, p.price_per_sqm) for p in merged] == [("A", 7_000), ("B", 6_000)]


@pytest.mark.parametrize(
    ("ppsqm", "threshold", "expected"),
    [(8_000, 20.0, True), (8_001, 20.0, False), (7_000, 30.0, True), (7_500, 30.0, False)],
)
def test_undervalued_threshold_is_inclusive(ppsqm: float, threshold: float, expected: bool) -> None:
    benchmarks = {"Olaya": DistrictBenchmark(median_price_per_sqm=10_000, listing_count=5)}
    assert value_listing(point("A", ppsqm), benchmarks, threshold).is_undervalued is expected


def test_outliers_and_thin_districts_are_never_undervalued() -> None:
    benchmarks = {"Olaya": DistrictBenchmark(median_price_per_sqm=10_000, listing_count=5)}
    assert value_listing(point("A", 1_000, outlier=True), benchmarks, 20.0).is_undervalued is False
    thin = value_listing(point("B", 1_000, district="Al_Malqa"), benchmarks, 20.0)
    assert (thin.benchmark, thin.discount_pct, thin.is_undervalued) == (None, None, False)


def test_undervalued_order_is_largest_discount_then_id() -> None:
    benchmarks = {"Olaya": DistrictBenchmark(median_price_per_sqm=10_000, listing_count=5)}
    points = [point("B", 7_000), point("A", 7_000), point("C", 5_000), point("D", 9_000)]
    assert undervalued_ids(points, benchmarks, 20.0) == ["C", "A", "B"]


# ── Same input → same output ──────────────────────────────────────────


RUN = [cleaned("R1", 10_000), cleaned("R2", 7_000), cleaned("R3", 11_000),
       cleaned("R4", 1_000, is_price_outlier=True, outlier_reason="x"), cleaned("M1", 9_000, district="Al_Malqa")]
STORED = [point("S1", 9_500), point("S2", 10_500), point("S3", 12_000), point("R1", 4_000)]


def test_value_run_is_deterministic_and_order_independent() -> None:
    first = value_run(RUN, STORED, 5, 20.0)
    assert value_run(RUN, STORED, 5, 20.0) == first
    shuffled_run, shuffled_stored = RUN[:], STORED[:]
    for _ in range(5):
        random.Random(_).shuffle(shuffled_run)
        random.Random(_ + 1).shuffle(shuffled_stored)
        assert value_run(shuffled_run, shuffled_stored, 5, 20.0) == first
    # R1's run snapshot (10,000) replaces its stored 4,000; R4 is an outlier.
    assert first.benchmarks == {"Olaya": DistrictBenchmark(median_price_per_sqm=10_250, listing_count=6)}
    assert first.undervalued_ids == ["R2"]


async def run_pipeline(state: AgentState, **setting_overrides: Any) -> str:
    with patch(f"{AGENT}.get_settings", return_value=settings(**setting_overrides)), \
            patch(POINTS, AsyncMock(return_value=STORED)):
        state = state.model_copy(update=await analyst_node(state))
    state = state.model_copy(update=await risk_node(state))
    return build_investment_report(state)


STATE = AgentState(run_id="run-1", use_mock_data=False, districts=["Olaya", "Al_Malqa"], cleaned_listings=RUN,
                   created_at="2026-12-30T20:00:00")


async def test_same_input_gives_the_same_report() -> None:
    with patch(LLM, AsyncMock(side_effect=AssertionError("no LLM call"))):
        reports = [await run_pipeline(STATE) for _ in range(3)]
    assert reports[0] == reports[1] == reports[2]
    assert "Olaya: 10,250 (median of 6 live listings, outliers excluded)" in reports[0]
    assert "Rule: at least 20% below the district median, not a flagged outlier (decided in code)." in reports[0]
    assert "R2 — Olaya · villa · 7,000 SAR/m² (32% below median)" in reports[0]


def llm_reply(text: str) -> AsyncMock:
    reply = MagicMock()
    reply.choices = [MagicMock(message=MagicMock(content=text))]
    return AsyncMock(return_value=reply)


GROUNDED = ("Olaya has a benchmark of 10,250 SAR/m² from 6 listings; 1 of the 4 Olaya listings in this run "
            "is at least 20% below it. 1 selected district had too few listings for a benchmark.")


def section(report: str, title: str) -> str:
    return report.split(title + "\n")[1].split("\n\n")[0]


async def test_grounded_commentary_gets_its_own_labeled_section() -> None:
    llm_call = llm_reply(GROUNDED)
    with patch(LLM, llm_call):
        report = await run_pipeline(STATE, analyst_commentary=True)
    assert llm_call.await_count == 1
    body = section(report, "ANALYST COMMENTARY")
    assert "Written by the LLM from the computed figures above (fact-checked" in body
    assert GROUNDED in body and report.count(GROUNDED) == 1
    # Every other section is identical with or without the commentary.
    without = await run_pipeline(STATE)
    assert report.replace(body, "") == without.replace(section(without, "ANALYST COMMENTARY"), "")
    assert "None (commentary off, failed, or rejected by the fact check)." in without


async def test_commentary_only_gets_aggregate_facts_no_listing_ids() -> None:
    llm_call = llm_reply(GROUNDED)
    with patch(LLM, llm_call):
        await run_pipeline(STATE, analyst_commentary=True)
    prompt = llm_call.await_args.kwargs["messages"][1]["content"]
    assert "R2" not in prompt and "listing_id" not in prompt
    assert '"benchmark_median_sar_per_sqm": 10250' in prompt and '"undervalued_threshold_pct": 20.0' in prompt


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("Olaya's benchmark is 10,500 SAR/m².", "number not in the facts: 10,500"),
        ("Olaya is 25% cheaper than average.", "number not in the facts: 25"),
        ("R2 is the best deal in Olaya.", "names a listing"),
        ("BAYUT-88105543 stands out.", "names a listing"),
        ("Al Malqa looks cheap.", "names a district without a benchmark: Al Malqa"),
    ],
)
async def test_ungrounded_commentary_is_rejected(text: str, problem: str) -> None:
    from src.agents.analyst.commentary import build_facts, grounding_problems

    valuation = value_run(RUN, STORED, 5, 20.0)
    facts = build_facts(valuation.benchmarks, valuation.undervalued_ids, RUN, STATE.districts, 20.0)
    assert problem in grounding_problems(text, facts, [c.listing_id for c in RUN])
    assert grounding_problems(GROUNDED, facts, [c.listing_id for c in RUN]) == []
    with patch(LLM, llm_reply(text)), patch(f"{AGENT}.get_settings", return_value=settings(analyst_commentary=True)), \
            patch(POINTS, AsyncMock(return_value=STORED)):
        update = await analyst_node(STATE)
    assert update["analysis_summary"] == "" and update["undervalued_listing_ids"] == ["R2"]


async def test_commentary_failure_is_skipped() -> None:
    with patch(LLM, AsyncMock(side_effect=RuntimeError("rate limited"))), \
            patch(f"{AGENT}.get_settings", return_value=settings(analyst_commentary=True)), \
            patch(POINTS, AsyncMock(return_value=STORED)):
        update = await analyst_node(STATE)
    assert update["analysis_summary"] == "" and update["undervalued_listing_ids"] == ["R2"]


async def test_threshold_comes_from_the_setting() -> None:
    with patch(f"{AGENT}.get_settings", return_value=settings(undervalued_discount=40.0)), \
            patch(POINTS, AsyncMock(return_value=STORED)):
        update = await analyst_node(STATE)
    assert update["undervalued_listing_ids"] == [] and update["undervalued_threshold_pct"] == 40.0


async def test_database_down_uses_this_runs_listings_only() -> None:
    with patch(f"{AGENT}.get_settings", return_value=settings()), \
            patch(POINTS, AsyncMock(side_effect=DataLayerError("down"))):
        update = await analyst_node(STATE)
    # Olaya has only 3 non-outlier listings in the run → no benchmark.
    assert update["district_benchmarks"] == {} and update["undervalued_listing_ids"] == []


async def test_stored_points_query_uses_the_runs_districts_and_mode() -> None:
    fetch = AsyncMock(return_value=[])
    with patch(f"{AGENT}.get_settings", return_value=settings()), patch(POINTS, fetch):
        await analyst_node(STATE)
    assert fetch.await_args.args == (["Al_Malqa", "Olaya"], False)


# ── Analyst, report and analytics API agree ───────────────────────────


def api_row(p: PricePoint) -> dict[str, Any]:
    return {"listing_id": p.listing_id, "run_id": "run-1", "title_en": "", "source_url": None, "price_sar": 1.0,
            "area_sqm": 1.0, "price_per_sqm": p.price_per_sqm, "district": p.district, "property_type": "villa",
            "is_waqf": False, "is_price_outlier": p.is_price_outlier, "normalized_at": None}


async def test_dashboard_scores_the_saved_run_exactly_like_the_analyst() -> None:
    valuation = value_run(RUN, STORED, 5, 20.0)
    # After the run is saved the dashboard sees the merged latest snapshots.
    saved = latest_points(STORED, [point(c.listing_id, c.price_per_sqm, c.district, c.is_price_outlier) for c in RUN])
    pool = MagicMock()
    pool.fetch = AsyncMock(side_effect=[[api_row(p) for p in saved], []])
    with patch("src.mcp_servers.postgres_server.analytics_repository.get_pool", return_value=pool), \
            patch("src.mcp_servers.postgres_server.analytics_repository.get_settings", return_value=settings()):
        page = await AnalyticsRepository().get_scored_listings(None, None, None, 50, 0)
    api = {item["listing_id"]: item for item in page["items"]}
    assert api["R2"]["district_median_price_per_sqm"] == valuation.benchmarks["Olaya"].median_price_per_sqm
    assert api["R2"]["benchmark_listing_count"] == valuation.benchmarks["Olaya"].listing_count
    in_run = {c.listing_id for c in RUN}
    assert sorted(i for i, item in api.items() if item["is_undervalued"] and i in in_run) == valuation.undervalued_ids


def test_report_discount_uses_the_same_rule() -> None:
    lines = opportunity_lines(["R2"], RUN, {"Olaya": 10_250})
    assert "(32% below median)" in lines[0]


def test_undervalued_discount_setting_default(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    for name in ("UNDERVALUED_DISCOUNT", "ANALYST_COMMENTARY"):
        monkeypatch.delenv(name, raising=False)
    base: dict[str, Any] = {"postgres_url": "postgresql://u:p@db/x", "postgres_user": "u", "postgres_password": "p",
                            "postgres_db": "x", "litellm_model": "groq/llama", "groq_api_key": "k"}
    defaults = Settings(**base, _env_file=None)  # type: ignore[call-arg]
    assert (defaults.undervalued_discount, defaults.analyst_commentary) == (20.0, True)
    monkeypatch.setenv("UNDERVALUED_DISCOUNT", "25")
    assert Settings(**base, _env_file=None).undervalued_discount == 25.0  # type: ignore[call-arg]
