import { HeatmapCard } from "../components/overview/HeatmapCard";
import { KpiSection } from "../components/overview/KpiSection";
import { UndervaluedList } from "../components/overview/UndervaluedList";

export function OverviewPage() {
  return (
    <div className="flex flex-col gap-6">
      <KpiSection />
      <div className="grid gap-6 xl:grid-cols-3">
        <div className="min-w-0 xl:col-span-2">
          <HeatmapCard />
        </div>
        <UndervaluedList />
      </div>
    </div>
  );
}
