import { ChartLine } from "lucide-react";
import { Suspense, lazy } from "react";

import { DistrictSelect } from "../components/filters/DistrictSelect";
import { TrendStatsRow, TrendStatsSkeleton } from "../components/trends/TrendStatsRow";
import { Card } from "../components/ui/Card";
import { CardHeader } from "../components/ui/CardHeader";
import { EmptyState } from "../components/ui/EmptyState";
import { ModeEmptyState } from "../components/ui/ModeEmptyState";
import { QueryContent } from "../components/ui/QueryContent";
import { SegmentedControl } from "../components/ui/SegmentedControl";
import { Skeleton } from "../components/ui/Skeleton";
import { useDataMode } from "../hooks/useDataMode";
import { useQueryState } from "../hooks/useQueryState";
import { useTrendData } from "../hooks/useTrendData";
import { humanize } from "../lib/format";
import { enumParam, stringParam } from "../lib/queryParams";
import { MAX_TREND_PANELS, computeTrendStats } from "../lib/trends";

const RANGES = ["30", "90", "180"] as const;
const RANGE_OPTIONS = RANGES.map((value) => ({ value, label: `${value}d` }));
const SCHEMA = { district: stringParam(), range: enumParam(RANGES, "90") };

// ECharts loads in its own chunk, in parallel with the data.
const PriceTrendChart = lazy(() =>
  import("../components/trends/PriceTrendChart").then((module) => ({ default: module.PriceTrendChart })),
);
const TrendSmallMultiples = lazy(() =>
  import("../components/trends/TrendSmallMultiples").then((module) => ({ default: module.TrendSmallMultiples })),
);

const NO_HISTORY = (
  <EmptyState
    icon={ChartLine}
    title="No price history in this range"
    description="Run the analysis pipeline (or the dev seeder scripts/seed_price_history.py) to record prices over time."
  />
);

export function TrendsPage() {
  const [{ district, range }, update] = useQueryState(SCHEMA);
  const [mode] = useDataMode();
  const days = Number(range);
  const { statsPoints, lines } = useTrendData(district, days, mode);
  const scope = district ? humanize(district) : "All districts";
  const chartSkeleton = <Skeleton className={`${district ? "h-90" : "h-112"} w-full rounded-xl`} />;

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-end gap-4">
        <DistrictSelect mode={mode} value={district} onChange={(value) => update({ district: value })} />
        <SegmentedControl label="Range" value={range} options={RANGE_OPTIONS} onChange={(value) => update({ range: value })} />
      </div>

      <QueryContent
        query={statsPoints}
        skeleton={<TrendStatsSkeleton />}
        errorTitle="Couldn't load price statistics"
        isEmpty={(points) => points.length === 0}
        empty={null}
      >
        {(points) => {
          const stats = computeTrendStats(points);
          return stats && <TrendStatsRow stats={stats} scope={scope} />;
        }}
      </QueryContent>

      <Card className="min-w-0">
        <CardHeader
          title={`Median price / m² · ${scope}`}
          subtitle={
            district
              ? `Daily median over the last ${days} days`
              : `Busiest ${MAX_TREND_PANELS} districts · daily median over ${days} days · shared y-axis`
          }
        />
        <QueryContent
          query={lines}
          skeleton={chartSkeleton}
          errorTitle="Couldn't load the price trend"
          isEmpty={(data) => data.length === 0}
          empty={<ModeEmptyState mode={mode} fallback={NO_HISTORY} />}
        >
          {(data) => (
            <Suspense fallback={chartSkeleton}>
              {district && data[0] ? <PriceTrendChart line={data[0]} /> : <TrendSmallMultiples lines={data} />}
            </Suspense>
          )}
        </QueryContent>
      </Card>
    </div>
  );
}
