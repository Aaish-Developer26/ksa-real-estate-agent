"""Defines conditional routing logic between graph nodes."""

from __future__ import annotations

from src.core.logging_setup import get_logger
from src.core.state import AgentState

logger = get_logger(__name__)


def route_after_sourcing(state: AgentState) -> str:
    """Route after the sourcing node completes.

    Args:
        state: Current pipeline state.

    Returns:
        "error_node" if sourcing failed; otherwise "cleaning_agent", even
        with zero listings, so the run still records its data funnel and
        ends as "no data" rather than as an error.
    """
    if state.current_phase == "sourcing_failed":
        logger.error("Routing to error: sourcing failed")
        return "error_node"
    logger.info("Routing to cleaning", extra={"raw_count": len(state.raw_listings)})
    return "cleaning_agent"


def route_after_cleaning(state: AgentState) -> str:
    """Route after the cleaning node completes.

    Args:
        state: Current pipeline state.

    Returns:
        "error_node" if cleaning failed; "no_data_node" when no listing
        survived cleaning (skips the Analyst, Risk and Report LLM calls);
        otherwise "analyst_agent".
    """
    if state.current_phase == "cleaning_failed":
        logger.error("Routing to error: cleaning failed")
        return "error_node"

    if not state.cleaned_listings:
        logger.warning("No usable listings — routing to no_data_node", extra={"funnel": state.data_funnel})
        return "no_data_node"

    logger.info(
        "Routing to analyst",
        extra={"cleaned_count": len(state.cleaned_listings)}
    )
    return "analyst_agent"


def route_after_analysis(state: AgentState) -> str:
    """Route after the analyst node completes.

    Args:
        state: Current pipeline state.

    Returns:
        "risk_agent" always — risk runs even if no undervalued listings
        were found. "error_node" only if analysis explicitly failed.
    """
    if state.current_phase == "analysis_failed":
        logger.error("Routing to error: analysis failed")
        return "error_node"
    logger.info("Routing to risk agent")
    return "risk_agent"


def route_after_risk(state: AgentState) -> str:
    """Route after the risk node completes.

    Args:
        state: Current pipeline state.

    Returns:
        "report_node" always — risk is the final agent before reporting.
        "error_node" only if risk assessment explicitly failed.
    """
    if state.current_phase == "risk_failed":
        logger.error("Routing to error: risk assessment failed")
        return "error_node"
    logger.info("Routing to report node")
    return "report_node"
