import { Building, Coins, Gauge, MapPinned, ShieldAlert, TrendingDown } from "lucide-react";

import { useKpis } from "../../api/hooks";
import type { KPIResponse } from "../../api/types";
import { useDataMode } from "../../hooks/useDataMode";
import { formatDateTime, formatInteger, formatSar } from "../../lib/format";
import { Card } from "../ui/Card";
import { EmptyState } from "../ui/EmptyState";
import { ModeEmptyState } from "../ui/ModeEmptyState";
import { QueryContent } from "../ui/QueryContent";
import { StatCard, StatCardSkeleton } from "../ui/StatCard";

const KPI_CARD_COUNT = 5;
const GRID = "grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5";

function KpiCards({ kpis }: { kpis: KPIResponse }) {
  return (
    <div className="flex flex-col gap-3">
      <p className="text-sm text-muted">Last completed run: {formatDateTime(kpis.last_run_at)}</p>
      <div className={GRID}>
        <StatCard label="Total listings" value={formatInteger(kpis.total_listings)} icon={Building} />
        <StatCard label="Districts" value={formatInteger(kpis.districts_covered)} icon={MapPinned} />
        <StatCard label="Median price / m²" value={formatSar(kpis.median_price_per_sqm)} icon={Coins} hint="All districts" />
        <StatCard
          label="Undervalued"
          value={formatInteger(kpis.undervalued_count)}
          icon={TrendingDown}
          hint={`≥ ${kpis.undervalued_threshold_pct}% below district median`}
          tone="primary"
        />
        <StatCard
          label="Risk flags"
          value={formatInteger(kpis.high_risk_flag_count)}
          icon={ShieldAlert}
          hint="High + critical"
          tone={kpis.high_risk_flag_count > 0 ? "danger" : "neutral"}
        />
      </div>
    </div>
  );
}

export function KpiSection() {
  const [mode] = useDataMode();
  const query = useKpis(mode);
  const skeleton = (
    <div className={GRID}>
      {Array.from({ length: KPI_CARD_COUNT }, (_, i) => (
        <StatCardSkeleton key={i} />
      ))}
    </div>
  );

  return (
    <QueryContent
      query={query}
      skeleton={skeleton}
      errorTitle="Couldn't load market KPIs"
      isEmpty={(kpis) => kpis.total_listings === 0}
      empty={
        <Card>
          <ModeEmptyState
            mode={mode}
            fallback={
              <EmptyState
                icon={Gauge}
                title="No listings analysed yet"
                description="Run the analysis pipeline to see market KPIs for Riyadh."
              />
            }
          />
        </Card>
      }
    >
      {(kpis) => <KpiCards kpis={kpis} />}
    </QueryContent>
  );
}
