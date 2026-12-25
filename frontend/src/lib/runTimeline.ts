import type { DataFunnel, PipelineMode, RunEvent, RunStatus, SourcingReport } from "../api/types";
import { parseFunnel } from "./runFunnel";
import { parseSourcingReport } from "./sourcingReport";

export interface PipelineStep {
  key: string;
  /** LangGraph node name the worker reports in events. */
  node: string;
  label: string;
  /** Payload count shown once the step is done (cumulative state counts). */
  countKey?: string;
  countLabel?: string;
}

export const PIPELINE_STEPS: readonly PipelineStep[] = [
  { key: "sourcing", node: "sourcing_agent", label: "Sourcing", countKey: "raw", countLabel: "raw listings" },
  { key: "cleaning", node: "cleaning_agent", label: "Cleaning", countKey: "cleaned", countLabel: "cleaned listings" },
  { key: "analyst", node: "analyst_agent", label: "Analyst", countKey: "undervalued", countLabel: "undervalued" },
  { key: "risk", node: "risk_agent", label: "Risk", countKey: "flags", countLabel: "compliance flags" },
  { key: "report", node: "report_node", label: "Report" },
];

const RUN_NODE = "run";
const SOURCING_NODE = "sourcing_agent";

export type StepStatus = "waiting" | "running" | "done" | "failed" | "skipped";
export type ProgressStatus = "idle" | RunStatus;

export interface StepState extends PipelineStep {
  status: StepStatus;
  startedAt: number | null;
  finishedAt: number | null;
  durationMs: number | null;
  count: number | null;
  message: string | null;
}

export interface RunProgress {
  status: ProgressStatus;
  steps: StepState[];
  /** The step that failed, if a pipeline step (rather than the run itself) failed. */
  failedStep: StepState | null;
  message: string | null;
  mode: PipelineMode | null;
  /** False once the event feed has ended without any events (runs recorded before timelines existed). */
  hasTimeline: boolean;
  /** Data funnel reported by the cleaning step (or the final run event), if any. */
  funnel: DataFunnel | null;
  /** What the sourcing step searched and found (completed or failed), if reported. */
  sourcing: SourcingReport | null;
}

/** Orders events by seq and drops duplicates (SSE reconnects and polling can overlap). */
export function mergeEvents(current: readonly RunEvent[], incoming: readonly RunEvent[]): RunEvent[] {
  const bySeq = new Map<number, RunEvent>();
  for (const event of [...current, ...incoming]) bySeq.set(event.seq, event);
  return [...bySeq.values()].sort((a, b) => a.seq - b.seq);
}

function initialStep(step: PipelineStep): StepState {
  return { ...step, status: "waiting", startedAt: null, finishedAt: null, durationMs: null, count: null, message: null };
}

/** The worker's measured step duration, when the finish event carries one. */
function storedDurationMs(event: RunEvent): number | null {
  const seconds = event.payload.duration_seconds;
  return typeof seconds === "number" ? Math.round(seconds * 1000) : null;
}

function applyStepEvent(step: StepState, event: RunEvent): StepState {
  const at = Date.parse(event.created_at);
  if (event.status === "started") return { ...step, status: "running", startedAt: at };
  const done = event.status === "completed";
  // Counts are only meaningful for a step that finished its work.
  const count = done && step.countKey ? event.payload[step.countKey] : undefined;
  return {
    ...step,
    status: done ? "done" : "failed",
    finishedAt: at,
    durationMs: storedDurationMs(event) ?? (step.startedAt === null ? null : at - step.startedAt),
    count: typeof count === "number" ? count : step.count,
    message: event.message,
  };
}

/** After a failed run: running steps failed with it, steps never reached were skipped. */
function settleAfterFailure(step: StepState): StepState {
  if (step.status === "running") return { ...step, status: "failed" };
  if (step.status === "waiting") return { ...step, status: "skipped" };
  return step;
}

/** A run with no usable listings skips Analyst / Risk / Report on purpose. */
function settleAfterNoData(step: StepState): StepState {
  return step.status === "waiting" ? { ...step, status: "skipped" } : step;
}

function terminalStatus(event: RunEvent): ProgressStatus {
  if (event.status !== "completed") return "failed";
  return event.payload.outcome === "no_data" ? "completed_no_data" : "completed";
}

function modeOf(event: RunEvent): PipelineMode | null {
  const mode = event.payload.mode;
  return mode === "demo" || mode === "live" ? mode : null;
}

/**
 * Turns a run's events into per-step states. `runStatus` (from GET /runs/{id})
 * fills in what events can't say: queued runs, and runs recorded before events existed.
 * `feedEnded` is true once the stream/poll has delivered every stored event.
 */
export function buildRunProgress(events: readonly RunEvent[], runStatus?: RunStatus, feedEnded = false): RunProgress {
  let steps = PIPELINE_STEPS.map(initialStep);
  let status: ProgressStatus = runStatus ?? "idle";
  let message: string | null = null;
  let mode: PipelineMode | null = null;
  let funnel: DataFunnel | null = null;
  let sourcing: SourcingReport | null = null;

  for (const event of mergeEvents([], events)) {
    funnel = parseFunnel(event.payload.funnel) ?? funnel;
    if (event.node === SOURCING_NODE) sourcing = parseSourcingReport(event.payload.sourcing) ?? sourcing;
    if (event.node === RUN_NODE) {
      if (event.status === "started") {
        status = "running";
        mode = modeOf(event) ?? mode;
      } else {
        status = terminalStatus(event);
        message = event.message;
      }
      continue;
    }
    steps = steps.map((step) => (step.node === event.node ? applyStepEvent(step, event) : step));
  }

  if (status === "failed") steps = steps.map(settleAfterFailure);
  if (status === "completed_no_data") steps = steps.map(settleAfterNoData);
  const failedStep = steps.find((step) => step.status === "failed") ?? null;
  return {
    status,
    steps,
    failedStep,
    // The failed step's own error is more specific than the run-level summary.
    message: failedStep?.message ?? message,
    mode,
    hasTimeline: events.length > 0 || !feedEnded,
    funnel,
    sourcing,
  };
}

/** Live elapsed time for a running step, final duration otherwise. */
export function stepElapsedMs(step: StepState, now: number): number | null {
  if (step.status === "running" && step.startedAt !== null) return Math.max(0, now - step.startedAt);
  return step.durationMs;
}
