import { describe, expect, it } from "vitest";

import type { RunEvent } from "../api/types";
import { buildRunProgress, mergeEvents, stepElapsedMs } from "./runTimeline";

const T0 = Date.parse("2026-11-04T09:00:00Z");

function event(seq: number, node: string, status: RunEvent["status"], payload: RunEvent["payload"] = {}, message: string | null = null): RunEvent {
  return { seq, node, status, message, payload, created_at: new Date(T0 + seq * 1000).toISOString() };
}

const statusOf = (events: RunEvent[], runStatus?: Parameters<typeof buildRunProgress>[1]) =>
  buildRunProgress(events, runStatus).steps.map((step) => `${step.key}:${step.status}`);

describe("mergeEvents", () => {
  it("orders by seq and drops duplicates from overlapping deliveries", () => {
    const merged = mergeEvents([event(2, "run", "started"), event(1, "run", "started")], [event(2, "run", "started"), event(3, "x", "started")]);
    expect(merged.map((e) => e.seq)).toEqual([1, 2, 3]);
  });
});

describe("buildRunProgress", () => {
  it("is idle with every step waiting before anything happens", () => {
    const progress = buildRunProgress([]);
    expect(progress.status).toBe("idle");
    expect(progress.steps.every((step) => step.status === "waiting")).toBe(true);
  });

  it("uses the run status for queued runs with no events yet", () => {
    expect(buildRunProgress([], "queued").status).toBe("queued");
  });

  it("tracks a running step, then done steps with duration and counts", () => {
    const events = [
      event(1, "run", "started", { mode: "demo" }),
      event(2, "sourcing_agent", "started"),
      event(5, "sourcing_agent", "completed", { raw: 50 }),
      event(6, "cleaning_agent", "started"),
    ];
    const progress = buildRunProgress(events);
    expect(progress.status).toBe("running");
    expect(progress.mode).toBe("demo");
    const [sourcing, cleaning] = progress.steps;
    expect(sourcing).toMatchObject({ status: "done", durationMs: 3000, count: 50 });
    expect(cleaning?.status).toBe("running");
    expect(stepElapsedMs(cleaning ?? progress.steps[0]!, T0 + 8000)).toBe(2000);
  });

  it("prefers the worker's measured step duration when the finish event carries one", () => {
    const events = [
      event(2, "sourcing_agent", "started"),
      event(5, "sourcing_agent", "completed", { raw: 9, duration_seconds: 2.4567 }),
    ];
    expect(buildRunProgress(events).steps[0]).toMatchObject({ status: "done", durationMs: 2457 });
  });

  it("handles events delivered out of order", () => {
    const events = [event(3, "sourcing_agent", "completed", { raw: 4 }), event(1, "run", "started"), event(2, "sourcing_agent", "started")];
    expect(statusOf(events)[0]).toBe("sourcing:done");
  });

  it("completes the whole pipeline", () => {
    const nodes = ["sourcing_agent", "cleaning_agent", "analyst_agent", "risk_agent", "report_node"];
    const events = [event(1, "run", "started"), ...nodes.flatMap((node, i) => [event(2 + i * 2, node, "started"), event(3 + i * 2, node, "completed", { flags: 7 })]), event(20, "run", "completed")];
    const progress = buildRunProgress(events, "completed");
    expect(progress.status).toBe("completed");
    expect(progress.steps.every((step) => step.status === "done")).toBe(true);
    expect(progress.steps[3]?.count).toBe(7);
    expect(progress.failedStep).toBeNull();
  });

  it("marks the failed step with its message and later steps as skipped", () => {
    const events = [
      event(1, "run", "started"),
      event(2, "sourcing_agent", "started"),
      event(3, "sourcing_agent", "completed", { raw: 50 }),
      event(4, "cleaning_agent", "started"),
      event(5, "cleaning_agent", "failed", {}, "LLM rate limited"),
      event(6, "error_node", "started"),
      event(7, "error_node", "completed"),
      event(8, "run", "failed", {}, "Pipeline failed at phase: cleaning_failed"),
    ];
    const progress = buildRunProgress(events);
    expect(statusOf(events)).toEqual(["sourcing:done", "cleaning:failed", "analyst:skipped", "risk:skipped", "report:skipped"]);
    expect(progress.failedStep?.label).toBe("Cleaning");
    expect(progress.failedStep?.count).toBeNull();
    expect(progress.steps[0]?.count).toBe(50);
    expect(progress.message).toBe("LLM rate limited");
  });

  it("fails a step that was still running when the run crashed", () => {
    const events = [event(1, "run", "started"), event(2, "analyst_agent", "started"), event(3, "run", "failed", {}, "worker lost")];
    const progress = buildRunProgress(events);
    expect(progress.failedStep?.key).toBe("analyst");
    expect(progress.message).toBe("worker lost");
  });

  it("flags runs without a recorded timeline only once the event feed has ended", () => {
    expect(buildRunProgress([], "completed", true).hasTimeline).toBe(false);
    // Detail can arrive before the events: don't claim "no timeline" yet.
    expect(buildRunProgress([], "completed", false).hasTimeline).toBe(true);
    expect(buildRunProgress([event(1, "run", "started")], "completed", true).hasTimeline).toBe(true);
  });
});

describe("buildRunProgress — no usable listings", () => {
  const funnel = { found: 4, valid: 0, dropped: 4, dropped_by_reason: { missing_area: 4 } };
  const events = [
    event(1, "run", "started", { mode: "demo" }),
    event(2, "sourcing_agent", "started"),
    event(3, "sourcing_agent", "completed", { raw: 4 }),
    event(4, "cleaning_agent", "started"),
    event(5, "cleaning_agent", "completed", { cleaned: 0, funnel }),
    event(6, "no_data_node", "started"),
    event(7, "no_data_node", "completed"),
    event(8, "run", "completed", { outcome: "no_data", funnel }, "No usable listings"),
  ];

  it("ends as completed_no_data with Analyst / Risk / Report skipped (not failed)", () => {
    const progress = buildRunProgress(events);
    expect(progress.status).toBe("completed_no_data");
    expect(statusOf(events)).toEqual(["sourcing:done", "cleaning:done", "analyst:skipped", "risk:skipped", "report:skipped"]);
    expect(progress.failedStep).toBeNull();
  });

  it("exposes the funnel as soon as cleaning reports it", () => {
    const midRun = buildRunProgress(events.slice(0, 5));
    expect(midRun.status).toBe("running");
    expect(midRun.funnel?.dropped_by_reason.missing_area).toBe(4);
    expect(midRun.funnel?.dropped_by_reason.out_of_scope).toBe(0);
  });

  it("keeps normal completed runs as completed", () => {
    expect(buildRunProgress([event(1, "run", "started"), event(2, "run", "completed", { outcome: "completed" })]).status).toBe("completed");
  });
});

describe("buildRunProgress — sourcing report", () => {
  const report = { mode: "live", queries: [{ tool: "search_real_estate", query: "Olaya", results: 0, error: "HTTP 401" }], search_errors: 1, outcome: "failed", reason: "All 1 searches failed" };

  it("reads the report from the sourcing step, completed or failed", () => {
    const progress = buildRunProgress([
      event(1, "run", "started", { mode: "live" }),
      event(2, "sourcing_agent", "started"),
      event(3, "sourcing_agent", "failed", { sourcing: report }, "All 1 searches failed"),
      event(4, "run", "failed", {}, "Pipeline failed at phase: sourcing_failed"),
    ]);
    expect(progress.sourcing?.outcome).toBe("failed");
    expect(progress.sourcing?.queries[0]?.error).toBe("HTTP 401");
    expect(progress.message).toBe("All 1 searches failed");
  });

  it("is null for runs recorded before sourcing reports existed", () => {
    expect(buildRunProgress([event(1, "sourcing_agent", "completed", { raw: 3 })]).sourcing).toBeNull();
  });
});
