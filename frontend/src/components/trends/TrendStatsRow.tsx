import { Activity, ArrowDownToLine, ArrowUpToLine, TrendingDown, TrendingUp } from "lucide-react";

import { formatDate, formatSar, formatSignedPercent } from "../../lib/format";
import type { TrendStats } from "../../lib/trends";
import { Card } from "../ui/Card";
import { Skeleton } from "../ui/Skeleton";
import { StatCard } from "../ui/StatCard";

const GRID = "grid gap-4 sm:grid-cols-2 xl:grid-cols-4";

export function TrendStatsRow({ stats, scope }: { stats: TrendStats; scope: string }) {
  const falling = stats.changePct !== null && stats.changePct < 0;
  return (
    <div className={GRID}>
      <StatCard label="Latest median / m²" value={formatSar(stats.latest)} icon={Activity} hint={`${scope} · ${formatDate(stats.to)}`} />
      <StatCard
        label="Change over range"
        value={formatSignedPercent(stats.changePct)}
        icon={falling ? TrendingDown : TrendingUp}
        hint={stats.changePct === null ? "Needs two or more points" : `Since ${formatDate(stats.from)}`}
      />
      <StatCard label="High" value={formatSar(stats.high)} icon={ArrowUpToLine} />
      <StatCard label="Low" value={formatSar(stats.low)} icon={ArrowDownToLine} />
    </div>
  );
}

export function TrendStatsSkeleton() {
  return (
    <div className={GRID} aria-busy="true">
      {Array.from({ length: 4 }, (_, i) => (
        <Card key={i} className="flex flex-col gap-3">
          <Skeleton className="h-4 w-28" />
          <Skeleton className="h-8 w-32" />
        </Card>
      ))}
    </div>
  );
}
