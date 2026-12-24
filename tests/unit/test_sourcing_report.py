"""Phase 6E.3a: live sourcing reports what it did and fails loudly, never silently.

A fake LLM (scripted responses) and a fake Brave search drive ``sourcing_node``;
no network calls are made.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from src.agents.sourcing import agent as sourcing
from src.agents.sourcing.prompts import USE_SEARCH_TOOL_REMINDER
from src.agents.sourcing.report import REASON_NO_RESULTS, SourcingReport
from src.core.exceptions import MCPServerError
from src.core.state import AgentState
from src.graph.report import build_no_data_report, no_data_reason

BRAVE = "src.mcp_servers.search_server.server._brave_search"


class FakeMessage:
    """Assistant message shaped like LiteLLM's (content, tool_calls, model_dump)."""

    def __init__(self, content: str = "", queries: tuple[str, ...] = ()) -> None:
        self.content = content
        self.tool_calls = [
            SimpleNamespace(
                id=f"call_{i}",
                function=SimpleNamespace(name="search_real_estate", arguments=json.dumps({"query": q, "count": 5})),
            )
            for i, q in enumerate(queries)
        ] or None

    def model_dump(self) -> dict[str, Any]:
        return {"role": "assistant", "content": self.content, "tool_calls": [{"id": c.id} for c in self.tool_calls or []]}


def reply(content: str = "", queries: tuple[str, ...] = ()) -> SimpleNamespace:
    """One fake ``acompletion`` response."""
    return SimpleNamespace(choices=[SimpleNamespace(message=FakeMessage(content, queries))])


def listing(n: int) -> dict[str, str]:
    return {"listing_id": f"AQAR-{n}", "source_url": f"https://sa.aqar.fm/listing/{n}", "raw_location": "Olaya"}


def hits(n: int) -> list[dict[str, str]]:
    return [{"title": f"t{i}", "url": f"https://sa.aqar.fm/listing/{i}", "snippet": "s"} for i in range(n)]


@pytest.fixture
def run_live() -> Iterator[Any]:
    """Run live sourcing for Olaya (cap 5) with scripted LLM replies and a fake Brave."""

    async def _run(replies: list[SimpleNamespace], brave: AsyncMock) -> tuple[dict[str, Any], AsyncMock]:
        fake_llm = AsyncMock(side_effect=replies)
        with patch.object(sourcing.llm, "acompletion", new=fake_llm), patch(BRAVE, new=brave):
            result = await sourcing.sourcing_node(
                AgentState(run_id="r", use_mock_data=False, districts=["Olaya"], max_listings_per_district=5)
            )
        return result, fake_llm

    yield _run


async def test_normal_run_reports_queries_results_and_counts(run_live: Any) -> None:
    replies = [reply(queries=("Olaya real estate listings for sale Riyadh",)), reply(json.dumps([listing(1), listing(2)]))]
    result, fake_llm = await run_live(replies, AsyncMock(return_value=hits(2)))

    assert result["current_phase"] == "sourcing_complete"
    assert len(result["raw_listings"]) == 2
    report = result["sourcing_report"]
    assert report["outcome"] == "ok" and report["reason"] is None
    assert report["queries"] == [
        {"tool": "search_real_estate", "query": "Olaya real estate listings for sale Riyadh", "results": 2, "error": None}
    ]
    assert report["tool_calls"] == 1 and report["results_total"] == 2
    assert report["search_errors"] == 0 and report["first_error"] is None
    assert report["items_parsed"] == 2 and report["items_kept"] == 2
    assert report["answered_without_tools"] is False
    assert fake_llm.await_count == 2


async def test_all_searches_failing_marks_sourcing_failed(run_live: Any) -> None:
    brave = AsyncMock(side_effect=MCPServerError("Brave Search request failed with HTTP 401"))
    replies = [reply(queries=("Olaya villas", "Olaya apartments"))]
    result, fake_llm = await run_live(replies, brave)

    assert result["current_phase"] == "sourcing_failed"
    assert "raw_listings" not in result
    message = result["errors"][0]["error"]
    assert message.startswith("All 2 searches failed") and "HTTP 401" in message
    report = result["sourcing_report"]
    assert report["outcome"] == "failed" and report["reason"] == message
    assert report["search_errors"] == 2 and "HTTP 401" in report["first_error"]
    assert fake_llm.await_count == 1  # no final call on top of failed searches


async def test_some_searches_failing_still_completes_and_counts_errors(run_live: Any) -> None:
    brave = AsyncMock(side_effect=[MCPServerError("timeout"), hits(1)])
    replies = [reply(queries=("q1", "q2")), reply(json.dumps([listing(1)]))]
    result, _ = await run_live(replies, brave)

    assert result["current_phase"] == "sourcing_complete"
    report = result["sourcing_report"]
    assert report["search_errors"] == 1 and report["first_error"] == "MCPServerError: timeout"
    assert [q["results"] for q in report["queries"]] == [0, 1]


async def test_model_skipping_tools_twice_fails_with_reason(run_live: Any) -> None:
    brave = AsyncMock()
    result, fake_llm = await run_live([reply("[]"), reply("[]")], brave)

    assert result["current_phase"] == "sourcing_failed"
    assert "without calling the search tool" in result["errors"][0]["error"]
    report = result["sourcing_report"]
    assert report["tool_skips"] == 2 and report["answered_without_tools"] is True
    assert report["outcome"] == "failed"
    brave.assert_not_called()
    retry_messages = fake_llm.await_args_list[1].kwargs["messages"]
    assert retry_messages[-1] == {"role": "user", "content": USE_SEARCH_TOOL_REMINDER}


async def test_model_skipping_tools_once_is_retried_and_recovers(run_live: Any) -> None:
    replies = [reply("I know some listings"), reply(queries=("Olaya",)), reply(json.dumps([listing(1)]))]
    result, fake_llm = await run_live(replies, AsyncMock(return_value=hits(1)))

    assert result["current_phase"] == "sourcing_complete"
    assert result["sourcing_report"]["tool_skips"] == 1
    assert result["sourcing_report"]["answered_without_tools"] is True
    assert fake_llm.await_count == 3


async def test_zero_results_is_no_data_not_failure(run_live: Any) -> None:
    result, fake_llm = await run_live([reply(queries=("Olaya",))], AsyncMock(return_value=[]))

    assert result["current_phase"] == "sourcing_complete"
    assert result["raw_listings"] == []
    report = result["sourcing_report"]
    assert report["outcome"] == "no_results" and report["reason"] == REASON_NO_RESULTS
    assert report["search_errors"] == 0
    assert fake_llm.await_count == 1  # nothing to extract → no final LLM call


async def test_results_but_nothing_extracted_says_so(run_live: Any) -> None:
    result, _ = await run_live([reply(queries=("Olaya",)), reply("[]")], AsyncMock(return_value=hits(3)))

    report = result["sourcing_report"]
    assert report["outcome"] == "no_listings_extracted"
    assert report["reason"] == "the model extracted 0 listings from 3 search results"


async def test_live_prompt_uses_display_names(run_live: Any) -> None:
    fake_llm = AsyncMock(side_effect=[reply(queries=("x",)), reply("[]")])
    with patch.object(sourcing.llm, "acompletion", new=fake_llm), patch(BRAVE, new=AsyncMock(return_value=[])):
        await sourcing.sourcing_node(AgentState(run_id="r", use_mock_data=False, districts=["Al_Malqa", "KAFD"]))
    prompt = fake_llm.await_args_list[0].kwargs["messages"][1]["content"]  # the user prompt (the list grows later)
    assert "Al Malqa, KAFD" in prompt and "Al_Malqa" not in prompt


async def test_demo_run_reports_mock_source() -> None:
    result = await sourcing.sourcing_node(AgentState(run_id="r", use_mock_data=True, districts=["Olaya"], max_listings_per_district=2))
    report = result["sourcing_report"]
    assert report["mode"] == "demo" and report["outcome"] == "ok"
    assert report["items_kept"] == 2 and report["queries"] == []


def test_no_data_report_states_sourcing_reason() -> None:
    report = SourcingReport().finish(items_parsed=0, items_kept=0).to_payload()
    state = AgentState(run_id="r", districts=["Al_Malqa"], sourcing_report=report,
                       data_funnel={"found": 0, "valid": 0, "dropped": 0, "dropped_by_reason": {}})
    assert no_data_reason(state) == REASON_NO_RESULTS
    assert f"Reason: {REASON_NO_RESULTS}" in build_no_data_report(state)


def test_no_data_reason_defers_to_funnel_when_listings_were_found() -> None:
    state = AgentState(run_id="r", sourcing_report={"reason": "x"}, data_funnel={"found": 3})
    assert no_data_reason(state) is None
