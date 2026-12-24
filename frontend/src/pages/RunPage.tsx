import { useQueryClient } from "@tanstack/react-query";
import { Play } from "lucide-react";
import { useEffect, useMemo } from "react";

import { isActiveRun, useRun, useRuns, useStartRun } from "../api/hooks";
import type { RunCreateRequest } from "../api/types";
import { RecentRuns } from "../components/runs/RecentRuns";
import { RunForm } from "../components/runs/RunForm";
import { RunFunnel } from "../components/runs/RunFunnel";
import { RunOutcome } from "../components/runs/RunOutcome";
import { RunSourcing } from "../components/runs/RunSourcing";
import { RunTimeline } from "../components/runs/RunTimeline";
import { Card } from "../components/ui/Card";
import { CardHeader } from "../components/ui/CardHeader";
import { EmptyState } from "../components/ui/EmptyState";
import { ErrorState } from "../components/ui/ErrorState";
import { useNow } from "../hooks/useNow";
import { useQueryState } from "../hooks/useQueryState";
import { useRunStream } from "../hooks/useRunStream";
import { stringParam } from "../lib/queryParams";
import { buildRunProgress } from "../lib/runTimeline";

const SCHEMA = { run: stringParam() };

export function RunPage() {
  const [{ run: runId }, update] = useQueryState(SCHEMA);
  const queryClient = useQueryClient();
  const runQuery = useRun(runId);
  const runs = useRuns();
  const stream = useRunStream(runId);
  const start = useStartRun();

  const progress = useMemo(
    () => buildRunProgress(stream.events, runQuery.data?.status, stream.finished),
    [stream.events, runQuery.data?.status, stream.finished],
  );
  const funnel = progress.funnel ?? runQuery.data?.data_funnel ?? null;
  const viewedActive = progress.status === "queued" || progress.status === "running";
  const runActive = viewedActive || (runs.data?.runs.some((run) => isActiveRun(run.status)) ?? false);
  const now = useNow(viewedActive);

  // Once the stream ends, pull the stored report and refresh the list.
  useEffect(() => {
    if (!stream.finished) return;
    void queryClient.invalidateQueries({ queryKey: ["runs", "detail", runId] });
    void queryClient.invalidateQueries({ queryKey: ["runs", "list"] });
  }, [stream.finished, runId, queryClient]);

  const startRun = (request: RunCreateRequest) =>
    start.mutate(request, { onSuccess: (created) => update({ run: created.run_id }) });
  const runAgain = () => {
    const params = runQuery.data?.params;
    if (params?.districts?.length) {
      startRun({
        districts: params.districts,
        max_listings_per_district: params.max_listings_per_district ?? 10,
        use_mock_data: runQuery.data?.use_mock_data ?? true,
      });
    }
  };

  return (
    <div className="flex flex-col gap-6">
      <div className="grid gap-6 xl:grid-cols-3">
        <RunForm onSubmit={startRun} isSubmitting={start.isPending} submitError={start.error} runActive={runActive} />
        <div className="flex min-w-0 flex-col gap-6 xl:col-span-2">
          <Card className="min-w-0">
            <CardHeader title="Agent timeline" subtitle={runId ? `Run ${runId}` : "No run selected"} />
            {!runId ? (
              <EmptyState icon={Play} title="No run selected" description="Start a run, or pick one from Recent runs to replay its timeline." />
            ) : runQuery.error ? (
              <ErrorState
                title="Couldn't load this run"
                message={runQuery.error.message}
                onRetry={() => void runQuery.refetch()}
                isRetrying={runQuery.isFetching}
              />
            ) : (
              <RunTimeline progress={progress} transport={stream.transport} now={now} />
            )}
          </Card>
          {runId && !runQuery.error && funnel && <RunFunnel funnel={funnel} />}
          {runId && !runQuery.error && progress.sourcing && <RunSourcing report={progress.sourcing} />}
          {runId && !runQuery.error && (
            <RunOutcome
              progress={progress}
              run={runQuery.data}
              funnel={funnel}
              onRunAgain={runAgain}
              runAgainDisabled={runActive || start.isPending}
            />
          )}
        </div>
      </div>
      <RecentRuns selectedRunId={runId} onSelect={(id) => update({ run: id })} />
    </div>
  );
}
