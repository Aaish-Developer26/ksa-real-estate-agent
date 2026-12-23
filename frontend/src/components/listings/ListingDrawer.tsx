import { useListing } from "../../api/hooks";
import type { DataMode } from "../../api/types";
import { humanize } from "../../lib/format";
import { Drawer } from "../ui/Drawer";
import { QueryContent } from "../ui/QueryContent";
import { Skeleton } from "../ui/Skeleton";
import { ListingDetails } from "./ListingDetails";

interface ListingDrawerProps {
  /** Listing to show; "" keeps the drawer closed. */
  listingId: string;
  mode: DataMode;
  onClose: () => void;
}

const DETAIL_SKELETON = (
  <div className="flex flex-col gap-3" aria-busy="true">
    <Skeleton className="h-6 w-3/4" />
    {Array.from({ length: 8 }, (_, i) => (
      <Skeleton key={i} className="h-8 w-full" />
    ))}
  </div>
);

/** Details drawer driven by a listing id (from the URL), fetched with GET /listings/{id}. */
export function ListingDrawer({ listingId, mode, onClose }: ListingDrawerProps) {
  const query = useListing(listingId, mode);
  const title = query.data ? `${humanize(query.data.district)} · ${humanize(query.data.property_type)}` : "Listing details";
  return (
    <Drawer open={listingId !== ""} title={title} onClose={onClose}>
      {listingId !== "" && (
        <QueryContent
          query={query}
          skeleton={DETAIL_SKELETON}
          errorTitle={`Couldn't load listing ${listingId}`}
          isEmpty={() => false}
          empty={null}
        >
          {(listing) => <ListingDetails listing={listing} />}
        </QueryContent>
      )}
    </Drawer>
  );
}
