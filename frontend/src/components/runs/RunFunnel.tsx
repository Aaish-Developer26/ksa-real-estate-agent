import type { DataFunnel } from "../../api/types";
import { formatInteger } from "../../lib/format";
import { funnelReasons } from "../../lib/runFunnel";
import { Card } from "../ui/Card";
import { CardHeader } from "../ui/CardHeader";

function Stage({ label, value, tone }: { label: string; value: number; tone: string }) {
  return (
    <div className="flex flex-col">
      <dt className="text-xs text-muted">{label}</dt>
      <dd className={`text-xl font-semibold tabular-nums ${tone}`}>{formatInteger(value)}</dd>
    </div>
  );
}

/** Found → valid → dropped, with the reasons listings were dropped. */
export function RunFunnel({ funnel }: { funnel: DataFunnel }) {
  const reasons = funnelReasons(funnel);
  return (
    <Card className="min-w-0">
      <CardHeader title="Data funnel" subtitle="Sourced listings that survived cleaning" />
      <dl className="flex flex-wrap items-end gap-x-6 gap-y-2">
        <Stage label="Found" value={funnel.found} tone="text-text" />
        <span aria-hidden="true" className="pb-1 text-muted">→</span>
        <Stage label="Valid" value={funnel.valid} tone={funnel.valid > 0 ? "text-primary-light" : "text-warn"} />
        <span aria-hidden="true" className="pb-1 text-muted">·</span>
        <Stage label="Dropped" value={funnel.dropped} tone={funnel.dropped > 0 ? "text-warn" : "text-muted"} />
        {funnel.flagged_outliers > 0 && (
          <>
            <span aria-hidden="true" className="pb-1 text-muted">·</span>
            <Stage label="Suspect (kept)" value={funnel.flagged_outliers} tone="text-warn" />
          </>
        )}
      </dl>
      {reasons.length > 0 && (
        <ul aria-label="Dropped by reason" className="mt-4 flex flex-col gap-1.5 text-sm">
          {reasons.map(({ reason, label, count }) => (
            <li key={reason} className="flex items-center justify-between gap-4 border-b border-border pb-1.5 last:border-0">
              <span className="text-muted">{label}</span>
              <span className="font-medium tabular-nums">{formatInteger(count)}</span>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
