"""Celery task definitions for the analysis pipeline."""

from __future__ import annotations

import asyncio
from typing import Any

from langchain_core.runnables import RunnableConfig

from src.core.exceptions import KSAAgentError
from src.core.logging_setup import get_logger
from src.workers.celery_app import celery_app

logger = get_logger(__name__)


async def _record_failure(run_id: str, emitter: Any, message: str) -> dict[str, Any]:
    """Emit the terminal failure event and mark the run failed; never raises.

    Args:
        run_id: Run identifier.
        emitter: The run's ``RunEventEmitter``.
        message: Failure description.

    Returns:
        The Celery task result dict for a failed run.
    """
    from src.mcp_servers.postgres_server.run_repository import RunRepository
    from src.workers.run_events import RUN_NODE

    await emitter.emit(RUN_NODE, "failed", message)
    try:
        await RunRepository().finish_run(run_id, "failed", message, 0)
    except Exception:
        logger.error(
            "Failed to record run failure in database",
            exc_info=True,
            extra={"run_id": run_id},
        )
    return {
        "run_id": run_id,
        "status": "failed",
        "current_phase": "failed",
        "investment_report": None,
        "error": message,
    }


async def _run_pipeline_async(
    run_id: str,
    districts: list[str],
    max_listings_per_district: int,
    use_mock_data: bool,
) -> dict[str, Any]:
    """Async orchestrator for the full LangGraph pipeline.

    Initializes the database pool, builds and runs the graph, and
    closes the pool on completion or error.

    This function is the single async entry point called by
    asyncio.run() from the synchronous Celery task. All async
    operations (pool init, graph execution, pool teardown) are
    contained here to ensure proper event loop lifecycle.

    Args:
        run_id: Unique identifier for this pipeline run.
        districts: List of Riyadh districts to analyze.
        max_listings_per_district: Max listings per district.
        use_mock_data: Whether to use mock dataset.

    Returns:
        Dict with run_id, status, current_phase, investment_report,
        and error fields.
    """
    from src.core.database import close_pool, initialize_pool
    from src.core.state import AgentState
    from src.graph.builder import build_graph
    from src.mcp_servers.postgres_server.repository import ListingRepository
    from src.mcp_servers.postgres_server.run_repository import RunRepository
    from src.workers.run_events import RUN_NODE, RunEventEmitter, stream_with_events

    logger.info(
        "Async pipeline orchestrator started",
        extra={"run_id": run_id, "districts": districts},
    )

    await initialize_pool()
    emitter = RunEventEmitter(run_id)
    try:
        repo = ListingRepository()
        run_repo = RunRepository()
        await run_repo.mark_running(run_id, use_mock_data)
        # Run parameters drive sourcing/cleaning through graph state.
        await emitter.emit(
            RUN_NODE,
            "started",
            payload={
                "mode": "demo" if use_mock_data else "live",
                "districts": districts,
                "max_listings_per_district": max_listings_per_district,
            },
        )

        graph = build_graph()
        config: RunnableConfig = {"configurable": {"thread_id": run_id}}

        initial_state = AgentState(
            run_id=run_id,
            current_phase="initialized",
            use_mock_data=use_mock_data,
            districts=districts,
            max_listings_per_district=max_listings_per_district,
        )

        counts = await stream_with_events(graph, initial_state, config, emitter)

        final_state_snapshot = graph.get_state(config)
        raw_values = final_state_snapshot.values

        # Handle both Pydantic BaseModel and dict state
        # AgentState is a Pydantic BaseModel — use attribute
        # access, not .get()
        if hasattr(raw_values, 'model_dump'):
            # Pydantic BaseModel — convert to dict first
            final_values = raw_values.model_dump()
        elif isinstance(raw_values, dict):
            final_values = raw_values
        else:
            # Fallback — try both access patterns
            final_values = {}
            for field in [
                'investment_report', 'current_phase',
                'cleaned_listings', 'compliance_flags',
                'raw_listings', 'analysis_summary',
                'district_benchmarks', 'undervalued_listing_ids',
                'errors',
            ]:
                try:
                    final_values[field] = getattr(raw_values, field, None)
                except Exception:
                    pass

        logger.info(
            "Final state extracted",
            extra={
                "run_id": run_id,
                "phase": final_values.get("current_phase", "unknown"),
                "cleaned_count": len(
                    final_values.get("cleaned_listings", [])
                ),
                "has_report": bool(
                    final_values.get("investment_report")
                ),
            }
        )

        # Persist raw_listings to database
        raw_listings_raw = final_values.get("raw_listings", [])
        raw_listing_dicts = []
        for item in raw_listings_raw:
            if hasattr(item, "model_dump"):
                raw_listing_dicts.append(item.model_dump())
            elif isinstance(item, dict):
                raw_listing_dicts.append(item)

        if raw_listing_dicts:
            try:
                inserted_raw = await repo.insert_raw_listings(
                    raw_listing_dicts, run_id, is_mock=use_mock_data
                )
                logger.info(
                    "Raw listings persisted",
                    extra={
                        "run_id": run_id,
                        "inserted": inserted_raw,
                        "total": len(raw_listing_dicts),
                    },
                )
            except Exception as raw_err:
                logger.warning(
                    "Raw listings persistence failed — continuing",
                    extra={"error": str(raw_err)},
                )

        # Persist cleaned_listings to database
        cleaned_listings_raw = final_values.get("cleaned_listings", [])
        cleaned_listings = []
        for item in cleaned_listings_raw:
            if hasattr(item, 'model_dump'):
                cleaned_listings.append(item.model_dump())
            elif isinstance(item, dict):
                cleaned_listings.append(item)

        if cleaned_listings:
            inserted = await repo.insert_cleaned_listings(
                cleaned_listings, run_id, is_mock=use_mock_data
            )
            logger.info(
                "Cleaned listings persisted",
                extra={"run_id": run_id, "inserted": inserted}
            )

        # Persist compliance_flags to database
        compliance_flags_raw = final_values.get("compliance_flags", [])
        flag_dicts = []
        for flag in compliance_flags_raw:
            if hasattr(flag, 'model_dump'):
                flag_dicts.append(flag.model_dump())
            elif isinstance(flag, dict):
                flag_dicts.append(flag)

        if flag_dicts:
            inserted_flags = await repo.insert_compliance_flags(
                flag_dicts, run_id
            )
            logger.info(
                "Compliance flags persisted",
                extra={"run_id": run_id, "inserted": inserted_flags}
            )

        # Insert price history
        for item in cleaned_listings_raw:
            try:
                if hasattr(item, 'price_per_sqm'):
                    price_sqm = item.price_per_sqm
                    lid = item.listing_id
                    dist = item.district or ""
                    psar = item.price_sar or 0.0
                else:
                    price_sqm = item.get('price_per_sqm')
                    lid = item.get('listing_id', '')
                    dist = item.get('district') or ""
                    psar = item.get('price_sar') or 0.0

                if price_sqm:
                    from datetime import datetime, timezone
                    await repo.insert_price_history(
                        listing_id=lid,
                        district=dist,
                        price_sar=float(psar),
                        price_per_sqm=float(price_sqm),
                        recorded_at=datetime.now(
                            timezone.utc
                        ).isoformat(),
                        is_mock=use_mock_data,
                    )
            except Exception as ph_err:
                logger.warning(
                    "Price history insert failed",
                    extra={"error": str(ph_err)}
                )

        # error_node ends the graph with current_phase="failed"
        report = str(final_values.get("investment_report", ""))
        phase = final_values.get("current_phase")
        run_failed = phase == "failed"
        no_data = phase == "no_data"
        run_status = "failed" if run_failed else "completed_no_data" if no_data else "completed"
        funnel = final_values.get("data_funnel") or {}
        sourcing_reason = (final_values.get("sourcing_report") or {}).get("reason")
        no_data_message = (
            f"No usable listings: {sourcing_reason}"
            if sourcing_reason and not funnel.get("found")
            else "No usable listings"
        )
        # Terminal event first, then status: the SSE stream ends once it sees a
        # terminal status, and must have the final event by then.
        await emitter.emit(
            RUN_NODE,
            "failed" if run_failed else "completed",
            report.splitlines()[0] if run_failed and report else no_data_message if no_data else None,
            {
                **counts, "outcome": "no_data" if no_data else run_status, "funnel": funnel,
                "step_durations": emitter.step_durations,
            },
        )
        await run_repo.finish_run(
            run_id, run_status, report, len(cleaned_listings), funnel,
            step_durations=emitter.step_durations,
        )

        logger.info("Pipeline finished", extra={"run_id": run_id, "run_status": run_status})

        return {
            "run_id": run_id,
            "status": "failed" if run_failed else "complete_no_data" if no_data else "complete",
            "current_phase": final_values.get("current_phase", "complete"),
            "investment_report": final_values.get("investment_report", ""),
            "error": None,
        }

    except KSAAgentError as exc:
        logger.error(
            "Pipeline KSAAgentError", exc_info=True, extra={"run_id": run_id, "error": str(exc)}
        )
        return await _record_failure(run_id, emitter, str(exc))

    except Exception as exc:
        logger.error(
            "Pipeline unexpected error", exc_info=True, extra={"run_id": run_id}
        )
        return await _record_failure(run_id, emitter, str(exc) or type(exc).__name__)

    finally:
        await close_pool()


@celery_app.task(  # type: ignore[untyped-decorator]
    name="src.workers.tasks.run_analysis_pipeline",
    bind=True,
    max_retries=3,
    default_retry_delay=60,
)
def run_analysis_pipeline(
    self: Any,
    run_id: str,
    districts: list[str],
    max_listings_per_district: int = 10,
    use_mock_data: bool = True,
) -> dict[str, Any]:
    """Celery task: execute the full LangGraph analysis pipeline.

    Synchronous Celery task that wraps the async pipeline orchestrator
    using asyncio.run(). Each invocation creates a fresh event loop —
    correct for Celery worker threads, which have no pre-existing
    event loop.

    Args:
        self: Celery task instance (bind=True).
        run_id: Unique pipeline run identifier.
        districts: Riyadh districts to analyze.
        max_listings_per_district: Max listings per district.
        use_mock_data: Use mock data instead of live search.

    Returns:
        Pipeline result dict with status and report.
    """
    logger.info(
        "Celery task started: run_id=%s mode=%s districts=%s cap=%d",
        run_id, "demo" if use_mock_data else "live", ",".join(districts), max_listings_per_district,
        extra={"run_id": run_id, "task_id": self.request.id},
    )

    try:
        result = asyncio.run(
            _run_pipeline_async(
                run_id=run_id,
                districts=districts,
                max_listings_per_district=max_listings_per_district,
                use_mock_data=use_mock_data,
            )
        )
        log = logger.error if result.get("status") == "failed" else logger.info
        log(
            "Celery task finished: run_id=%s status=%s",
            run_id, result.get("status"),
            extra={"run_id": run_id, "task_id": self.request.id, "error": result.get("error")},
        )
        return result

    except Exception as exc:
        logger.error(
            "Celery task failed, scheduling retry",
            exc_info=True,
            extra={"run_id": run_id},
        )
        raise self.retry(exc=exc, countdown=60)
