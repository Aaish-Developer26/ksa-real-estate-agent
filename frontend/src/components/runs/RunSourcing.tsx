import { CircleAlert, TriangleAlert } from "lucide-react";

import type { SourcingReport } from "../../api/types";
import { formatInteger } from "../../lib/format";
import { sourcingExplanation } from "../../lib/sourcingReport";
import { Card } from "../ui/Card";
import { CardHeader } from "../ui/CardHeader";

function Stat({ label, value, tone = "text-text" }: { label: string; value: number; tone?: string }) {
  return (
    <div className="flex flex-col">
      <dt className="text-xs text-muted">{label}</dt>
      <dd className={`text-xl font-semibold tabular-nums ${tone}`}>{formatInteger(value)}</dd>
    </div>
  );
}

function Explanation({ report }: { report: SourcingReport }) {
  const text = sourcingExplanation(report);
  if (!text) return null;
  const failed = report.outcome === "failed";
  const Icon = failed ? CircleAlert : TriangleAlert;
  return (
    <div
      role={failed ? "alert" : "status"}
      className={`mt-4 flex gap-2 rounded-lg border p-3 text-sm ${failed ? "border-danger/40 bg-danger/10" : "border-warn/40 bg-warn/10"}`}
    >
      <Icon className={`mt-0.5 size-4 shrink-0 ${failed ? "text-danger" : "text-warn"}`} aria-hidden="true" />
      <div className="flex min-w-0 flex-col gap-1">
        <p>{text}</p>
        {report.reason && <p className="font-mono text-xs break-words text-muted">{report.reason}</p>}
      </div>
    </div>
  );
}

function QueryList({ report }: { report: SourcingReport }) {
  if (report.queries.length === 0) return null;
  return (
    <ul aria-label="Search queries" className="mt-4 flex flex-col gap-1.5 text-sm">
      {report.queries.map((query, index) => (
        <li key={`${index}-${query.query}`} className="flex flex-col gap-0.5 border-b border-border pb-1.5 last:border-0">
          <div className="flex items-center justify-between gap-4">
            <span className="min-w-0 truncate font-mono text-xs" title={query.query}>
              {query.query}
            </span>
            <span className={`shrink-0 font-medium tabular-nums ${query.error ? "text-danger" : query.results === 0 ? "text-warn" : ""}`}>
              {query.error ? "failed" : `${formatInteger(query.results)} results`}
            </span>
          </div>
          {query.error && <span className="font-mono text-xs break-words text-danger">{query.error}</span>}
        </li>
      ))}
    </ul>
  );
}

/** What the sourcing step searched and found, with a plain-language reason when it came back empty or failed. */
export function RunSourcing({ report }: { report: SourcingReport }) {
  if (report.mode === "demo") {
    return (
      <Card className="min-w-0">
        <CardHeader title="Sourcing" subtitle="Demo run: listings come from the mock dataset, no searches were made" />
        <dl className="flex flex-wrap items-end gap-x-6 gap-y-2">
          <Stat label="In dataset" value={report.items_parsed} />
          <Stat label="Kept (districts, cap)" value={report.items_kept} tone={report.items_kept > 0 ? "text-primary-light" : "text-warn"} />
        </dl>
        <Explanation report={report} />
      </Card>
    );
  }
  return (
    <Card className="min-w-0">
      <CardHeader title="Sourcing" subtitle="Searches the model made and what came back" />
      <dl className="flex flex-wrap items-end gap-x-6 gap-y-2">
        <Stat label="Searches" value={report.queries.length} />
        <Stat label="Results" value={report.results_total} tone={report.results_total > 0 ? "text-text" : "text-warn"} />
        <Stat label="Search errors" value={report.search_errors} tone={report.search_errors > 0 ? "text-danger" : "text-muted"} />
        <Stat label="Listings parsed" value={report.items_parsed} />
        <Stat label="Kept after cap" value={report.items_kept} tone={report.items_kept > 0 ? "text-primary-light" : "text-warn"} />
      </dl>
      {report.answered_without_tools && (
        <p className="mt-3 text-sm text-muted">
          The model answered without searching {report.tool_skips === 1 ? "once" : `${report.tool_skips} times`} and was asked again to use the search tool.
        </p>
      )}
      <Explanation report={report} />
      <QueryList report={report} />
    </Card>
  );
}
