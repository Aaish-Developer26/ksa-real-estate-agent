import { ArrowRight, TrendingDown } from "lucide-react";
import { Link } from "react-router-dom";

import { useListings, useMeta } from "../../api/hooks";
import { useDataMode } from "../../hooks/useDataMode";
import { withDataMode } from "../../lib/dataMode";
import { noUndervaluedText } from "../../lib/valuation";
import { ListingsTable } from "../listings/ListingsTable";
import { Card } from "../ui/Card";
import { CardHeader } from "../ui/CardHeader";
import { EmptyState } from "../ui/EmptyState";
import { QueryContent } from "../ui/QueryContent";
import { Skeleton } from "../ui/Skeleton";

const TOP_N = 8;

function TableSkeleton() {
  return (
    <div className="flex flex-col gap-2" aria-busy="true">
      {Array.from({ length: TOP_N }, (_, i) => (
        <Skeleton key={i} className="h-9 w-full" />
      ))}
    </div>
  );
}

export function UndervaluedList() {
  const [mode] = useDataMode();
  const query = useListings({ data_mode: mode, undervalued_only: true, limit: TOP_N });
  const { data: meta } = useMeta(mode);
  const viewAll = (
    <Link
      to={withDataMode("/explorer", mode)}
      className="inline-flex shrink-0 items-center gap-1 rounded-lg px-2 py-1 text-sm font-medium text-primary-light transition hover:bg-surface-2"
    >
      View all <ArrowRight className="size-4" aria-hidden="true" />
    </Link>
  );

  return (
    <Card className="flex min-w-0 flex-col">
      <CardHeader title="Top undervalued" subtitle="Biggest discount vs district median" action={viewAll} />
      <QueryContent
        query={query}
        skeleton={<TableSkeleton />}
        errorTitle="Couldn't load undervalued listings"
        isEmpty={(page) => page.items.length === 0}
        empty={
          <EmptyState
            icon={TrendingDown}
            title="No undervalued listings"
            description={noUndervaluedText(meta?.undervalued_threshold_pct)}
          />
        }
      >
        {(page) => <ListingsTable listings={page.items} />}
      </QueryContent>
    </Card>
  );
}
