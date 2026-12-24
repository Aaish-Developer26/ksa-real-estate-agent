import { ArrowRight, RotateCcw, TriangleAlert } from "lucide-react";
import { Link } from "react-router-dom";

import type { DataFunnel, RunDetail } from "../../api/types";
import { modeOfRun, withDataMode } from "../../lib/dataMode";
import { funnelReasons, noDataHint } from "../../lib/runFunnel";
import { sourcingExplanation } from "../../lib/sourcingReport";
import type { RunProgress } from "../../lib/runTimeline";
import { Card } from "../ui/Card";
import { CardHeader } from "../ui/CardHeader";
import { Skeleton } from "../ui/Skeleton";

interface RunOutcomeProps {
  progress: RunProgress;
  run: RunDetail | undefined;
  funnel: DataFunnel | null;
  onRunAgain: () => void;
  runAgainDisabled: boolean;
}

function Report({ report }: { report: string | null | undefined }) {
  if (report === undefined) return <Skeleton className="h-48 w-full" />;
  if (!report) return <p className="text-sm text-muted">The run finished without a report.</p>;
  return (
    <pre className="max-h-[32rem] overflow-auto rounded-lg border border-border bg-background p-4 font-mono text-xs leading-relaxed whitespace-pre-wrap text-text">
      {report}
    </pre>
  );
}

/** Report once completed; failed step, message and "Run again" once failed. Nothing while running. */
function RunAgainButton({ onClick, disabled }: { onClick: () => void; disabled: boolean }) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      className="inline-flex items-center gap-2 rounded-lg border border-primary-dark bg-primary-dark/30 px-3 py-1.5 text-sm font-medium text-primary-light transition hover:shadow-glow disabled:opacity-50"
    >
      <RotateCcw className="size-4" aria-hidden="true" /> Run again
    </button>
  );
}

interface NoUsableListingsProps {
  funnel: DataFunnel | null;
  sourcingHint: string | null;
  onRunAgain: () => void;
  runAgainDisabled: boolean;
}

function NoUsableListings({ funnel, sourcingHint, onRunAgain, runAgainDisabled }: NoUsableListingsProps) {
  const reasons = funnel ? funnelReasons(funnel) : [];
  // Nothing sourced: sourcing knows why. Otherwise cleaning's drop reasons do.
  const hint = (!funnel || funnel.found === 0) && sourcingHint ? sourcingHint : noDataHint(funnel);
  return (
    <Card role="status" className="flex min-w-0 flex-col gap-3 border-warn/40">
      <div className="flex items-center gap-2">
        <TriangleAlert className="size-5 text-warn" aria-hidden="true" />
        <h2 className="font-semibold">No usable listings</h2>
      </div>
      <p className="text-sm text-muted">
        {funnel ? `0 of ${funnel.found} sourced listings passed cleaning. ` : ""}
        Analysis, risk and report were skipped, so no LLM credits were spent on them.
      </p>
      {reasons.length > 0 && (
        <ul className="flex flex-wrap gap-2 text-sm">
          {reasons.map(({ reason, label, count }) => (
            <li key={reason} className="rounded-lg border border-warn/40 bg-warn/10 px-2 py-1 text-warn">
              {label}: <span className="font-semibold tabular-nums">{count}</span>
            </li>
          ))}
        </ul>
      )}
      <p className="text-sm">{hint}</p>
      <div>
        <RunAgainButton onClick={onRunAgain} disabled={runAgainDisabled} />
      </div>
    </Card>
  );
}

export function RunOutcome({ progress, run, funnel, onRunAgain, runAgainDisabled }: RunOutcomeProps) {
  if (progress.status === "completed_no_data") {
    const sourcingHint = progress.sourcing ? sourcingExplanation(progress.sourcing) : null;
    return <NoUsableListings funnel={funnel} sourcingHint={sourcingHint} onRunAgain={onRunAgain} runAgainDisabled={runAgainDisabled} />;
  }
  if (progress.status === "completed") {
    return (
      <Card className="min-w-0">
        <CardHeader
          title="Investment report"
          action={
            <Link
              to={withDataMode("/explorer?undervalued=true", run ? modeOfRun(run.use_mock_data) : "live")}
              className="inline-flex shrink-0 items-center gap-1 rounded-lg px-2 py-1 text-sm font-medium text-primary-light transition hover:bg-surface-2"
            >
              Explore undervalued listings <ArrowRight className="size-4" aria-hidden="true" />
            </Link>
          }
        />
        <Report report={run?.report} />
      </Card>
    );
  }
  if (progress.status !== "failed") return null;
  return (
    <Card role="alert" className="flex min-w-0 flex-col gap-3 border-danger/40">
      <div className="flex items-center gap-2">
        <TriangleAlert className="size-5 text-danger" aria-hidden="true" />
        <h2 className="font-semibold">{progress.failedStep ? `${progress.failedStep.label} failed` : "Run failed"}</h2>
      </div>
      {progress.message && <p className="font-mono text-sm break-words text-muted">{progress.message}</p>}
      <div>
        <RunAgainButton onClick={onRunAgain} disabled={runAgainDisabled} />
      </div>
    </Card>
  );
}
