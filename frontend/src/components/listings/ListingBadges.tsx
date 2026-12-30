import type { AnalyticsListing, ComplianceFlagSummary, Severity } from "../../api/types";
import { discountBadge, listingFlagBadges, outlierBadge, riskBadge, severityBadge } from "../../lib/listingBadges";
import { Badge } from "../ui/Badge";

export function DiscountBadge({ discountPct }: { discountPct: number | null }) {
  const { label, tone } = discountBadge(discountPct);
  return <Badge tone={tone}>{label}</Badge>;
}

export function OutlierBadge({ listing }: { listing: AnalyticsListing }) {
  const badge = outlierBadge(listing);
  if (badge === null) return null;
  return (
    <span title={listing.outlier_reason ?? undefined}>
      <Badge tone={badge.tone}>{badge.label}</Badge>
    </span>
  );
}

export function RiskBadge({ flags }: { flags: readonly ComplianceFlagSummary[] }) {
  const { label, tone } = riskBadge(flags);
  return <Badge tone={tone}>{label}</Badge>;
}

export function SeverityBadge({ severity }: { severity: Severity }) {
  const { label, tone } = severityBadge(severity);
  return <Badge tone={tone}>{label}</Badge>;
}

export function FlagBadges({ listing }: { listing: AnalyticsListing }) {
  return (
    <span className="inline-flex flex-wrap gap-1">
      {listingFlagBadges(listing).map(({ label, tone }) => (
        <Badge key={label} tone={tone}>
          {label}
        </Badge>
      ))}
    </span>
  );
}
