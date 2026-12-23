import { useMemo } from "react";

import { formatSar, formatSignedPercent } from "../../lib/format";
import { type TrendLine, computeTrendStats, sharedRange } from "../../lib/trends";
import { PriceTrendChart } from "./PriceTrendChart";

function Panel({ line, yRange }: { line: TrendLine; yRange: ReturnType<typeof sharedRange> }) {
  const stats = computeTrendStats(line.points);
  return (
    <li className="flex min-w-0 flex-col gap-2 rounded-xl border border-border bg-surface-2/40 p-4">
      <h3 className="text-sm font-semibold">{line.label}</h3>
      <p className="flex items-baseline justify-between gap-2 text-sm">
        <span className="font-semibold tabular-nums">{formatSar(stats?.latest ?? null)}</span>
        <span className="text-xs tabular-nums text-muted">{formatSignedPercent(stats?.changePct ?? null)}</span>
      </p>
      <PriceTrendChart line={line} variant="mini" {...(yRange ? { yRange } : {})} />
    </li>
  );
}

/** One mini chart per district on a shared y-axis, so panels compare directly. */
export function TrendSmallMultiples({ lines }: { lines: readonly TrendLine[] }) {
  const yRange = useMemo(() => sharedRange(lines), [lines]);
  return (
    <ul className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      {lines.map((line) => (
        <Panel key={line.id} line={line} yRange={yRange} />
      ))}
    </ul>
  );
}
