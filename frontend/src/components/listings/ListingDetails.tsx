import { ShieldCheck } from "lucide-react";
import type { ReactNode } from "react";

import type { ListingDetail } from "../../api/types";
import { formatDate, formatDateTime, formatInteger, formatSar, humanize } from "../../lib/format";
import { DiscountBadge, FlagBadges, OutlierBadge, SeverityBadge } from "./ListingBadges";
import { SourceLink } from "./SourceLink";

function Detail({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-4 py-2">
      <dt className="text-sm text-muted">{label}</dt>
      <dd className="text-right text-sm font-medium tabular-nums">{children}</dd>
    </div>
  );
}

function ComplianceFlags({ listing }: { listing: ListingDetail }) {
  if (listing.compliance_flags.length === 0) {
    return (
      <p className="flex items-center gap-2 text-sm text-muted">
        <ShieldCheck className="size-4 text-primary-light" aria-hidden="true" /> No compliance flags raised.
      </p>
    );
  }
  return (
    <ul className="flex flex-col gap-2">
      {listing.compliance_flags.map((flag) => (
        <li key={flag.id} className="rounded-lg border border-border bg-surface-2 p-3">
          <div className="flex items-center justify-between gap-2">
            <span className="text-sm font-medium">{humanize(flag.flag_type)}</span>
            <SeverityBadge severity={flag.severity} />
          </div>
          {flag.description !== null && <p className="mt-1 text-sm text-muted">{flag.description}</p>}
          {flag.flagged_at !== null && <p className="mt-1 text-xs text-muted">Flagged {formatDateTime(flag.flagged_at)}</p>}
        </li>
      ))}
    </ul>
  );
}

/** "SAR 10,250 (median of 6 listings)", or why there is no benchmark. */
export function benchmarkText(listing: Pick<ListingDetail, "district_median_price_per_sqm" | "benchmark_listing_count">): string {
  if (listing.district_median_price_per_sqm === null) return "No benchmark — too few listings in this district";
  const count = listing.benchmark_listing_count;
  return `${formatSar(listing.district_median_price_per_sqm)}${count === null ? "" : ` (median of ${count} listings)`}`;
}

export function ListingDetails({ listing }: { listing: ListingDetail }) {
  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-2">
        {listing.title_en !== null && <p className="text-base">{listing.title_en}</p>}
        <div className="flex flex-wrap items-center gap-2">
          <DiscountBadge discountPct={listing.discount_vs_district_median_pct} />
          <OutlierBadge listing={listing} />
          <FlagBadges listing={listing} />
        </div>
      </div>

      <section aria-labelledby="listing-pricing">
        <h3 id="listing-pricing" className="mb-1 text-xs font-medium uppercase tracking-wide text-muted">
          Pricing
        </h3>
        <dl className="divide-y divide-border">
          <Detail label="Price">{formatSar(listing.price_sar)}</Detail>
          <Detail label="Area">{formatInteger(listing.area_sqm)} m²</Detail>
          <Detail label="Price / m²">{formatSar(listing.price_per_sqm)}</Detail>
          <Detail label="District benchmark / m²">{benchmarkText(listing)}</Detail>
          <Detail label="Undervalued">{listing.is_undervalued ? "Yes" : "No"}</Detail>
          <Detail label="Price check">{listing.is_price_outlier ? "Suspect — verify" : "Within district range"}</Detail>
        </dl>
        {listing.is_price_outlier && listing.outlier_reason !== null && (
          <p role="note" className="mt-2 rounded-lg border border-warn/40 bg-surface-2 p-3 text-sm text-muted">
            Outlier: {listing.outlier_reason}. Not counted as an undervalued opportunity.
          </p>
        )}
      </section>

      <section aria-labelledby="listing-identity">
        <h3 id="listing-identity" className="mb-1 text-xs font-medium uppercase tracking-wide text-muted">
          Listing
        </h3>
        <dl className="divide-y divide-border">
          <Detail label="District">{humanize(listing.district)}</Detail>
          <Detail label="Property type">{humanize(listing.property_type)}</Detail>
          <Detail label="Ad licence (as listed)">{listing.ad_licence_number ?? "Not shown"}</Detail>
          <Detail label="Waqf property">{listing.is_waqf ? "Yes" : "No"}</Detail>
          <Detail label="Listed on">{listing.normalized_at === null ? "Unknown" : formatDate(listing.normalized_at)}</Detail>
          <Detail label="Listing ID">{listing.listing_id}</Detail>
        </dl>
        <p className="mt-2 text-xs text-muted">
          Licence numbers aren&apos;t verified here — check the listing with REGA&apos;s advertisement licence inquiry.
        </p>
        <p className="mt-1 text-xs text-muted">
          <span className="font-medium text-warn">Zone: verify</span> — non-Saudi ownership is allowed only inside
          REGA-designated zones; check REGA&apos;s zone map for this district.
        </p>
        <div className="mt-3">
          <SourceLink url={listing.source_url} district={listing.district} withText />
        </div>
      </section>

      <section aria-labelledby="listing-compliance">
        <h3 id="listing-compliance" className="mb-2 text-xs font-medium uppercase tracking-wide text-muted">
          Compliance flags
        </h3>
        <ComplianceFlags listing={listing} />
      </section>
    </div>
  );
}
