import { Grid3x3 } from "lucide-react";
import { Suspense, lazy } from "react";

import { useHeatmap } from "../../api/hooks";
import { useDataMode } from "../../hooks/useDataMode";
import { HEATMAP_SUBTITLE } from "../../lib/valuation";
import { Card } from "../ui/Card";
import { CardHeader } from "../ui/CardHeader";
import { EmptyState } from "../ui/EmptyState";
import { ModeEmptyState } from "../ui/ModeEmptyState";
import { QueryContent } from "../ui/QueryContent";
import { Skeleton } from "../ui/Skeleton";

// ECharts is the largest dependency; load it in its own chunk, in parallel with the data.
const PriceHeatmap = lazy(() =>
  import("../charts/PriceHeatmap").then((module) => ({ default: module.PriceHeatmap })),
);

export function HeatmapCard() {
  const [mode] = useDataMode();
  const query = useHeatmap(mode);
  const skeleton = <Skeleton className="h-80 w-full rounded-xl" />;

  return (
    <Card className="min-w-0">
      <CardHeader title="Price heatmap" subtitle={HEATMAP_SUBTITLE} />
      <QueryContent
        query={query}
        skeleton={skeleton}
        errorTitle="Couldn't load the price heatmap"
        isEmpty={(heatmap) => heatmap.cells.length === 0}
        empty={
          <ModeEmptyState
            mode={mode}
            fallback={
              <EmptyState
                icon={Grid3x3}
                title="No market data yet"
                description="Run the analysis pipeline to populate district and property-type prices."
              />
            }
          />
        }
      >
        {(heatmap) => (
          <Suspense fallback={skeleton}>
            <PriceHeatmap data={heatmap} />
          </Suspense>
        )}
      </QueryContent>
    </Card>
  );
}
