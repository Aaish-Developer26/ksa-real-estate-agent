import { SearchX } from "lucide-react";
import { useEffect } from "react";

import { useListings } from "../api/hooks";
import { ExplorerFilters } from "../components/explorer/ExplorerFilters";
import { EXPLORER_SCHEMA, hasActiveFilters, toListingsParams } from "../components/explorer/explorerParams";
import { ListingDrawer } from "../components/listings/ListingDrawer";
import { ListingsTable } from "../components/listings/ListingsTable";
import { Card } from "../components/ui/Card";
import { EmptyState } from "../components/ui/EmptyState";
import { ModeEmptyState } from "../components/ui/ModeEmptyState";
import { Pagination, pageCount } from "../components/ui/Pagination";
import { QueryContent } from "../components/ui/QueryContent";
import { Skeleton } from "../components/ui/Skeleton";
import { useDataMode } from "../hooks/useDataMode";
import { useQueryState } from "../hooks/useQueryState";

const TABLE_SCROLL = "max-h-[65vh]";

function TableSkeleton({ rows }: { rows: number }) {
  return (
    <div className="flex flex-col gap-2" aria-busy="true">
      {Array.from({ length: rows }, (_, i) => (
        <Skeleton key={i} className="h-10 w-full" />
      ))}
    </div>
  );
}

export function ExplorerPage() {
  const [state, update] = useQueryState(EXPLORER_SCHEMA);
  const [mode] = useDataMode();
  const params = toListingsParams(state, mode);
  const query = useListings(params);
  const page = params.offset / params.limit + 1;

  // A stale URL (e.g. page=9 after filters shrank the result) snaps back to the last page.
  const total = query.data?.total;
  useEffect(() => {
    if (total !== undefined && total > 0 && page > pageCount(total, params.limit)) {
      update({ page: pageCount(total, params.limit) });
    }
  }, [total, page, params.limit, update]);

  return (
    <div className="flex flex-col gap-6">
      <ExplorerFilters mode={mode} state={state} onChange={update} />
      <Card className="flex min-w-0 flex-col gap-4">
        <QueryContent
          query={query}
          skeleton={<TableSkeleton rows={params.limit} />}
          errorTitle="Couldn't load listings"
          isEmpty={(data) => data.total === 0}
          empty={
            <ModeEmptyState
              mode={hasActiveFilters(state) ? "all" : mode}
              fallback={
                <EmptyState icon={SearchX} title="No listings match these filters" description="Try another district or property type, or lower the minimum discount." />
              }
            />
          }
        >
          {(data) => (
            <>
              <ListingsTable
                listings={data.items}
                onSelect={(listing) => update({ listing: listing.listing_id })}
                showFlags
                scrollClassName={TABLE_SCROLL}
              />
              <Pagination
                page={page}
                pageSize={params.limit}
                total={data.total}
                onPageChange={(next) => update({ page: next })}
                isFetching={query.isFetching}
              />
            </>
          )}
        </QueryContent>
      </Card>
      <ListingDrawer listingId={state.listing} mode={mode} onClose={() => update({ listing: "" })} />
    </div>
  );
}
