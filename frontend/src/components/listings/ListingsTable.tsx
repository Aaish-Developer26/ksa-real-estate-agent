import type { MouseEvent } from "react";

import type { AnalyticsListing } from "../../api/types";
import { formatInteger, formatSar, formatSarCompact, humanize } from "../../lib/format";
import { DiscountBadge, FlagBadges, OutlierBadge, RiskBadge } from "./ListingBadges";
import { SourceLink } from "./SourceLink";

/*
 * Container-query layout: in a narrow card Type, Area and Price fold into
 * sub-lines, Risk stacks under Discount, flags and the source link sit
 * beside the district; from @2xl (672px of card) every column shows.
 */
const CELL_PAD = "px-1.25 py-2 @2xl:px-3";
const CELL = `whitespace-nowrap ${CELL_PAD}`;
const WIDE_ONLY = "hidden @2xl:table-cell";
const NARROW_ONLY = "text-[11px] text-muted @2xl:hidden";
const NARROW_STACK = "mt-1 @2xl:hidden";

interface Column {
  label: string;
  numeric?: boolean;
  wideOnly?: boolean;
  flagsOnly?: boolean;
  srOnly?: boolean;
}

const COLUMNS: readonly Column[] = [
  { label: "District" },
  { label: "Type", wideOnly: true },
  { label: "Area m²", numeric: true, wideOnly: true },
  { label: "Price", numeric: true, wideOnly: true },
  { label: "Price / m²", numeric: true },
  { label: "Discount" },
  { label: "Risk", wideOnly: true },
  { label: "Flags", wideOnly: true, flagsOnly: true },
  { label: "Source", wideOnly: true, srOnly: true },
];

interface ListingsTableProps {
  listings: readonly AnalyticsListing[];
  /** Makes rows open details: row click for pointers, a district button for keyboards. */
  onSelect?: (listing: AnalyticsListing) => void;
  /** Adds the RERA / Waqf / foreign-ownership flag badges. */
  showFlags?: boolean;
  scrollClassName?: string;
}

interface RowProps {
  listing: AnalyticsListing;
  onSelect: ((listing: AnalyticsListing) => void) | undefined;
  showFlags: boolean;
}

function DistrictCell({ listing, onSelect, showFlags }: RowProps) {
  const name = humanize(listing.district);
  return (
    <td className={CELL_PAD}>
      <div className="flex items-center gap-0.5 whitespace-nowrap font-medium">
        {onSelect ? (
          <button
            type="button"
            onClick={() => onSelect(listing)}
            aria-label={`Open details for ${name} listing ${listing.listing_id}`}
            className="rounded text-left hover:text-primary-light"
          >
            {name}
          </button>
        ) : (
          name
        )}
        <span className="@2xl:hidden">
          <SourceLink url={listing.source_url} district={listing.district} />
        </span>
      </div>
      <div className={NARROW_ONLY}>
        {humanize(listing.property_type)} · <span className="whitespace-nowrap">{formatInteger(listing.area_sqm)} m²</span>
      </div>
      {showFlags && (
        <div className={NARROW_STACK}>
          <FlagBadges listing={listing} />
        </div>
      )}
    </td>
  );
}

function ListingRow({ listing, onSelect, showFlags }: RowProps) {
  // Pointer users can click anywhere on the row; links and buttons keep their own behaviour.
  const handleClick = (event: MouseEvent<HTMLTableRowElement>) => {
    if (onSelect && !(event.target instanceof Element && event.target.closest("a, button"))) onSelect(listing);
  };
  return (
    <tr onClick={handleClick} className={`transition-colors hover:bg-surface-2 ${onSelect ? "cursor-pointer" : ""}`}>
      <DistrictCell listing={listing} onSelect={onSelect} showFlags={showFlags} />
      <td className={`${CELL} ${WIDE_ONLY} text-muted`}>{humanize(listing.property_type)}</td>
      <td className={`${CELL} ${WIDE_ONLY} text-right tabular-nums`}>{formatInteger(listing.area_sqm)}</td>
      <td className={`${CELL} ${WIDE_ONLY} text-right tabular-nums`}>{formatSar(listing.price_sar)}</td>
      <td className={`${CELL} text-right tabular-nums`}>
        <div>{formatSar(listing.price_per_sqm)}</div>
        {listing.price_sar !== null && <div className={NARROW_ONLY}>{formatSarCompact(listing.price_sar)}</div>}
      </td>
      <td className={CELL}>
        <div className="flex flex-wrap items-center gap-1">
          <DiscountBadge discountPct={listing.discount_vs_district_median_pct} />
          <OutlierBadge listing={listing} />
        </div>
        <div className={NARROW_STACK}>
          <RiskBadge flags={listing.compliance_flags} />
        </div>
      </td>
      <td className={`${CELL} ${WIDE_ONLY}`}>
        <RiskBadge flags={listing.compliance_flags} />
      </td>
      {showFlags && (
        <td className={`${CELL} ${WIDE_ONLY}`}>
          <FlagBadges listing={listing} />
        </td>
      )}
      <td className={`${CELL} ${WIDE_ONLY}`}>
        <SourceLink url={listing.source_url} district={listing.district} />
      </td>
    </tr>
  );
}

/** Rows render in API order (discount desc); the table never re-sorts. */
export function ListingsTable({ listings, onSelect, showFlags = false, scrollClassName = "max-h-112" }: ListingsTableProps) {
  const columns = COLUMNS.filter((column) => showFlags || !column.flagsOnly);
  return (
    <div className="@container">
      <div className={`${scrollClassName} overflow-auto rounded-lg border border-border`}>
        <table className="w-full text-xs @2xl:text-sm">
          <thead className="sticky top-0 z-10 bg-surface-2 text-xs text-muted">
            <tr>
              {columns.map(({ label, numeric, wideOnly, srOnly }) => (
                <th
                  key={label}
                  scope="col"
                  className={`${CELL} font-medium ${numeric ? "text-right" : "text-left"} ${wideOnly ? WIDE_ONLY : ""}`}
                >
                  {srOnly ? <span className="sr-only">{label}</span> : label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {listings.map((listing) => (
              <ListingRow key={listing.listing_id} listing={listing} onSelect={onSelect} showFlags={showFlags} />
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
