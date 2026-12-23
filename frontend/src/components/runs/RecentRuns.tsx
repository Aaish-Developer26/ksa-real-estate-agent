import { Clock } from "lucide-react";

import { useRuns } from "../../api/hooks";
import type { RunSummary } from "../../api/types";
import { formatDateTime, formatDuration, formatInteger } from "../../lib/format";
import { Badge } from "../ui/Badge";
import { Card } from "../ui/Card";
import { CardHeader } from "../ui/CardHeader";
import { EmptyState } from "../ui/EmptyState";
import { QueryContent } from "../ui/QueryContent";
import { Skeleton } from "../ui/Skeleton";
import { RunStatusBadge } from "./RunStatusBadge";

interface RecentRunsProps {
  selectedRunId: string;
  onSelect: (runId: string) => void;
}

function RunRow({ run, selected, onSelect }: { run: RunSummary; selected: boolean; onSelect: () => void }) {
  const districts = run.params.districts?.length ?? 0;
  const finished = run.status === "completed" || run.status === "completed_no_data" || run.status === "failed";
  return (
    <li>
      <button
        type="button"
        onClick={onSelect}
        aria-current={selected ? "true" : undefined}
        className={`grid w-full grid-cols-[auto_1fr_auto] items-center gap-x-4 gap-y-1 rounded-lg px-3 py-2.5 text-left text-sm transition hover:bg-surface-2 sm:grid-cols-[13rem_1fr_6rem_6rem_6rem] ${selected ? "bg-surface-2 shadow-glow" : ""}`}
      >
        <span className="flex items-center gap-1.5">
          <RunStatusBadge status={run.status} />
          <Badge tone={run.use_mock_data ? "neutral" : "warn"}>{run.use_mock_data ? "Demo" : "Live"}</Badge>
        </span>
        <span className="truncate font-mono text-xs text-muted" title={run.run_id}>
          {run.run_id.slice(0, 8)} · {formatDateTime(run.created_at)}
        </span>
        <span className="text-right tabular-nums sm:text-left">{formatDuration(run.duration_seconds === null ? null : run.duration_seconds * 1000)}</span>
        <span className="hidden tabular-nums text-muted sm:block">{finished ? `${formatInteger(run.total_listings)} listings` : "—"}</span>
        <span className="hidden text-muted sm:block">{districts} district{districts === 1 ? "" : "s"}</span>
      </button>
    </li>
  );
}

/** Recent runs; picking one replays its stored timeline. */
export function RecentRuns({ selectedRunId, onSelect }: RecentRunsProps) {
  const query = useRuns();
  return (
    <Card className="min-w-0">
      <CardHeader title="Recent runs" subtitle="Select a run to replay its timeline" />
      <QueryContent
        query={query}
        skeleton={
          <div className="flex flex-col gap-2" aria-busy="true">
            {Array.from({ length: 4 }, (_, i) => (
              <Skeleton key={i} className="h-10 w-full" />
            ))}
          </div>
        }
        errorTitle="Couldn't load recent runs"
        isEmpty={(data) => data.runs.length === 0}
        empty={<EmptyState icon={Clock} title="No runs yet" description="Start a run above to see it here." />}
      >
        {(data) => (
          <ul className="flex flex-col gap-1">
            {data.runs.map((run) => (
              <RunRow key={run.run_id} run={run} selected={run.run_id === selectedRunId} onSelect={() => onSelect(run.run_id)} />
            ))}
          </ul>
        )}
      </QueryContent>
    </Card>
  );
}
