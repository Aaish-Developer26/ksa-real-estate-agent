import { CircleCheck, CircleDashed, CircleMinus, CircleX, Radio, type LucideIcon } from "lucide-react";

import type { StreamTransport } from "../../hooks/useRunStream";
import { formatDuration, formatInteger } from "../../lib/format";
import { type RunProgress, type StepState, type StepStatus, stepElapsedMs } from "../../lib/runTimeline";
import { Badge } from "../ui/Badge";
import { RunStatusBadge } from "./RunStatusBadge";

const STEP_LOOK: Record<StepStatus, { label: string; icon: LucideIcon; marker: string }> = {
  waiting: { label: "Waiting", icon: CircleDashed, marker: "border-border text-muted" },
  running: { label: "Running", icon: Radio, marker: "border-primary text-primary-light shadow-glow animate-pulse" },
  done: { label: "Done", icon: CircleCheck, marker: "border-primary-dark bg-primary-dark/30 text-primary-light" },
  failed: { label: "Failed", icon: CircleX, marker: "border-danger bg-danger/10 text-danger" },
  skipped: { label: "Skipped", icon: CircleMinus, marker: "border-border text-muted opacity-60" },
};

const TRANSPORT_LABEL: Partial<Record<StreamTransport, string>> = {
  connecting: "Connecting…",
  sse: "Live (SSE)",
  polling: "Polling every 2 s",
};

function Step({ step, now, last }: { step: StepState; now: number; last: boolean }) {
  const look = STEP_LOOK[step.status];
  const Icon = look.icon;
  const elapsed = stepElapsedMs(step, now);
  return (
    <li className="relative flex gap-4 pb-6 last:pb-0">
      {!last && <span aria-hidden="true" className="absolute top-9 bottom-0 left-4 w-px bg-border" />}
      <span className={`z-10 flex size-8 shrink-0 items-center justify-center rounded-full border ${look.marker}`}>
        <Icon className="size-4" aria-hidden="true" />
      </span>
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
          <h3 className="font-medium">{step.label}</h3>
          <span className="text-xs tabular-nums text-muted">
            {look.label}
            {elapsed !== null && ` · ${formatDuration(elapsed)}`}
          </span>
        </div>
        {step.count !== null && step.countLabel !== undefined && (
          <p className="text-sm text-muted">
            <span className="font-semibold tabular-nums text-text">{formatInteger(step.count)}</span> {step.countLabel}
          </p>
        )}
        {step.status === "failed" && step.message && <p className="text-sm text-danger">{step.message}</p>}
      </div>
    </li>
  );
}

interface RunTimelineProps {
  progress: RunProgress;
  transport: StreamTransport;
  now: number;
}

export function RunTimeline({ progress, transport, now }: RunTimelineProps) {
  const transportLabel = TRANSPORT_LABEL[transport];
  const current = progress.steps.find((step) => step.status === "running");
  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-center gap-2">
        <RunStatusBadge status={progress.status} />
        {progress.mode && <Badge tone={progress.mode === "live" ? "warn" : "neutral"}>{progress.mode === "live" ? "Live search" : "Demo data"}</Badge>}
        {transportLabel && <Badge>{transportLabel}</Badge>}
      </div>
      <p className="sr-only" aria-live="polite">
        {current ? `${current.label} running` : `Run ${progress.status}`}
      </p>
      {!progress.hasTimeline ? (
        <p className="text-sm text-muted">This run finished before agent progress was recorded, so there is no timeline to replay.</p>
      ) : (
        <ol aria-label="Agent timeline">
          {progress.steps.map((step, i) => (
            <Step key={step.key} step={step} now={now} last={i === progress.steps.length - 1} />
          ))}
        </ol>
      )}
    </div>
  );
}
