import type { AnalyticsListing, ComplianceFlagSummary, Severity } from "../api/types";
import type { Tone } from "../components/ui/Badge";

export type RiskLevel = Severity | "none";

export interface BadgeSpec {
  label: string;
  tone: Tone;
}

const SEVERITY_RANK: Record<Severity, number> = { low: 1, medium: 2, high: 3, critical: 4 };

const RISK_BADGES: Record<RiskLevel, BadgeSpec> = {
  none: { label: "None", tone: "neutral" },
  low: { label: "Low", tone: "neutral" },
  medium: { label: "Medium", tone: "warn" },
  high: { label: "High", tone: "danger" },
  critical: { label: "Critical", tone: "critical" },
};

/** Highest severity across a listing's compliance flags; "none" when unflagged. */
export function highestRisk(flags: readonly ComplianceFlagSummary[]): RiskLevel {
  let level: RiskLevel = "none";
  for (const { severity } of flags) {
    if (level === "none" || SEVERITY_RANK[severity] > SEVERITY_RANK[level]) level = severity;
  }
  return level;
}

export function riskBadge(flags: readonly ComplianceFlagSummary[]): BadgeSpec {
  return RISK_BADGES[highestRisk(flags)];
}

export function severityBadge(severity: Severity): BadgeSpec {
  return RISK_BADGES[severity];
}

/** Regulatory badges shown when the listing data carries them (RERA, Waqf, foreign ownership). */
export function listingFlagBadges(
  listing: Pick<AnalyticsListing, "rera_number" | "is_waqf" | "is_foreign_ownership_restricted">,
): BadgeSpec[] {
  const badges: BadgeSpec[] = [
    listing.rera_number ? { label: "RERA", tone: "primary" } : { label: "No RERA", tone: "warn" },
  ];
  if (listing.is_waqf) badges.push({ label: "Waqf", tone: "warn" });
  if (listing.is_foreign_ownership_restricted) badges.push({ label: "Foreign restricted", tone: "neutral" });
  return badges;
}

/** Shown for a price/m² outlier: an apparent discount that must be verified, not an opportunity. */
export function outlierBadge(listing: Pick<AnalyticsListing, "is_price_outlier">): BadgeSpec | null {
  return listing.is_price_outlier ? { label: "Suspect — verify", tone: "warn" } : null;
}

/** 23.4 → "-23%" (below median); -5 → "+5%" (above median). */
export function discountBadge(discountPct: number): BadgeSpec {
  const rounded = Math.round(discountPct);
  if (rounded > 0) return { label: `-${rounded}%`, tone: "primary" };
  if (rounded < 0) return { label: `+${Math.abs(rounded)}%`, tone: "neutral" };
  return { label: "0%", tone: "neutral" };
}
