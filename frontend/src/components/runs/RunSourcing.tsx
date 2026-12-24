import { CircleAlert, TriangleAlert } from "lucide-react";

import type { SourcingReport } from "../../api/types";
import { formatInteger } from "../../lib/format";
import { portalRows, portalTotals, sourcingDrops, sourcingExplanation } from "../../lib/sourcingReport";
import { Card } from "../ui/Card";
import { CardHeader } from "../ui/CardHeader";

function Stat({ label, value, tone = "text-text" }: { label: string; value: string; tone?: string }) {
  return (
    <div className="flex flex-col">
      <dt className="text-xs text-muted">{label}</dt>
      <dd className={`text-xl font-semibold tabular-nums ${tone}`}>{value}</dd>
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

const COLUMNS = [
  ["results", "Results"],
  ["single_listings", "Single listings"],
  ["with_price", "With price"],
  ["with_area", "With area"],
  ["with_both", "Price + area"],
  ["kept", "Kept"],
] as const;

function PortalTable({ report }: { report: SourcingReport }) {
  const rows = portalRows(report);
  if (rows.length === 0) return null;
  const totals = portalTotals(report);
  return (
    <div className="mt-4 overflow-x-auto">
      <table aria-label="Results per portal" className="w-full text-sm tabular-nums">
        <thead>
          <tr className="border-b border-border text-xs text-muted">
            <th scope="col" className="py-1.5 pr-4 text-left font-medium">Portal</th>
            {COLUMNS.map(([key, label]) => (
              <th key={key} scope="col" className="px-2 py-1.5 text-right font-medium">{label}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.portal} className="border-b border-border last:border-0">
              <th scope="row" className="py-1.5 pr-4 text-left font-normal">{row.label}</th>
              {COLUMNS.map(([key]) => (
                <td key={key} className={`px-2 py-1.5 text-right ${key === "kept" && row.kept > 0 ? "font-semibold text-primary-light" : ""}`}>
                  {formatInteger(row[key])}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
        {rows.length > 1 && (
          <tfoot>
            <tr className="border-t border-border font-semibold">
              <th scope="row" className="py-1.5 pr-4 text-left">Total</th>
              {COLUMNS.map(([key]) => (
                <td key={key} className="px-2 py-1.5 text-right">{formatInteger(totals[key])}</td>
              ))}
            </tr>
          </tfoot>
        )}
      </table>
    </div>
  );
}

function DropList({ report }: { report: SourcingReport }) {
  const drops = sourcingDrops(report);
  if (drops.length === 0) return null;
  return (
    <div className="mt-4">
      <h3 className="mb-1.5 text-xs font-medium text-muted">Not kept, by reason</h3>
      <ul aria-label="Not kept, by reason" className="flex flex-wrap gap-2 text-sm">
        {drops.map(({ reason, label, count }) => (
          <li key={reason} className="rounded-lg border border-border bg-surface-2 px-2 py-1">
            {label}: <span className="font-semibold tabular-nums">{formatInteger(count)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function QueryList({ report }: { report: SourcingReport }) {
  if (report.queries.length === 0) return null;
  return (
    <details className="mt-4 text-sm">
      <summary className="cursor-pointer text-xs font-medium text-muted">
        Queries ({report.queries_used}{report.query_budget ? ` of ${report.query_budget} allowed` : ""})
      </summary>
      <ul aria-label="Search queries" className="mt-2 flex flex-col gap-1.5">
        {report.queries.map((query, index) => (
          <li key={`${index}-${query.query}`} className="flex flex-col gap-0.5 border-b border-border pb-1.5 last:border-0">
            <div className="flex items-center justify-between gap-4">
              <span className="min-w-0 truncate font-mono text-xs" title={query.query}>{query.query}</span>
              <span className={`shrink-0 text-xs tabular-nums ${query.error ? "text-danger" : query.kept === 0 ? "text-warn" : "text-muted"}`}>
                {query.error
                  ? "failed"
                  : `${formatInteger(query.results)} results · ${formatInteger(query.single_listings)} single · ${formatInteger(query.kept)} kept`}
              </span>
            </div>
            {query.error && <span className="font-mono text-xs break-words text-danger">{query.error}</span>}
          </li>
        ))}
      </ul>
    </details>
  );
}

/** What sourcing searched and kept, per portal, with a plain-language reason when it came back empty or failed. */
export function RunSourcing({ report }: { report: SourcingReport }) {
  if (report.mode === "demo") {
    return (
      <Card className="min-w-0">
        <CardHeader title="Sourcing" subtitle="Demo run: listings come from the mock dataset, no searches were made" />
        <dl className="flex flex-wrap items-end gap-x-6 gap-y-2">
          <Stat label="In dataset" value={formatInteger(report.items_parsed)} />
          <Stat label="Kept (districts, cap)" value={formatInteger(report.items_kept)} tone={report.items_kept > 0 ? "text-primary-light" : "text-warn"} />
        </dl>
        <Explanation report={report} />
      </Card>
    );
  }
  const totals = portalTotals(report);
  return (
    <Card className="min-w-0">
      <CardHeader
        title="Sourcing"
        subtitle="Public search-result snippets only: no listing pages fetched, no LLM calls"
      />
      <dl className="flex flex-wrap items-end gap-x-6 gap-y-2">
        <Stat label="Queries" value={report.query_budget ? `${report.queries_used} / ${report.query_budget}` : formatInteger(report.queries_used)} />
        <Stat label="Results" value={formatInteger(report.results_total)} tone={report.results_total > 0 ? "text-text" : "text-warn"} />
        <Stat label="Single listings" value={formatInteger(totals.single_listings)} />
        <Stat label="Price + area" value={formatInteger(totals.with_both)} />
        <Stat label="Kept" value={formatInteger(report.items_kept)} tone={report.items_kept > 0 ? "text-primary-light" : "text-warn"} />
        {report.search_errors > 0 && <Stat label="Search errors" value={formatInteger(report.search_errors)} tone="text-danger" />}
      </dl>
      <Explanation report={report} />
      <PortalTable report={report} />
      <DropList report={report} />
      <QueryList report={report} />
    </Card>
  );
}
