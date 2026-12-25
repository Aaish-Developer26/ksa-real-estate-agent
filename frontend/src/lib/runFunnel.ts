import type { DataFunnel, DropReason } from "../api/types";

export const DROP_REASON_LABELS: Record<DropReason, string> = {
  non_listing_url: "Not a listing page",
  missing_price: "Missing price",
  missing_area: "Missing area",
  implausible_area: "Implausible area",
  implausible_price_per_sqm: "Implausible price / m²",
  unknown_district: "Unknown district",
  out_of_scope: "Outside selected districts",
  failed_validation: "Failed validation",
};

const DROP_REASONS = Object.keys(DROP_REASON_LABELS) as DropReason[];

const HINTS: Record<DropReason, string> = {
  non_listing_url: "Search results pointed at portal or news pages instead of listings — try a Demo run or other districts.",
  missing_price: "Most sourced listings had no price. Try other districts or a higher listing cap.",
  missing_area: "Most sourced listings had no area (m²), so price per m² can't be computed. Try other districts or a higher cap.",
  implausible_area: "Listed areas were outside the plausible range (too small or too large) — likely parsing errors.",
  implausible_price_per_sqm:
    "Prices per m² were outside the plausible range — often a rent read as a sale price. Try other districts.",
  unknown_district: "Listing locations didn't match any known Riyadh district.",
  out_of_scope: "Listings were found, but outside the districts you selected. Add those districts or pick others.",
  failed_validation: "Listings were found but failed schema validation.",
};

export interface FunnelReason {
  reason: DropReason;
  label: string;
  count: number;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

/** Validates a funnel from an event payload or API response (unknown shape → null). */
export function parseFunnel(value: unknown): DataFunnel | null {
  if (!isRecord(value) || !isRecord(value.dropped_by_reason)) return null;
  const { found, valid, dropped } = value;
  if (typeof found !== "number" || typeof valid !== "number" || typeof dropped !== "number") return null;
  const reasons = value.dropped_by_reason;
  const droppedByReason = Object.fromEntries(
    DROP_REASONS.map((reason) => [reason, typeof reasons[reason] === "number" ? reasons[reason] : 0]),
  ) as Record<DropReason, number>;
  const flagged = typeof value.flagged_outliers === "number" ? value.flagged_outliers : 0;
  return { found, valid, dropped, dropped_by_reason: droppedByReason, flagged_outliers: flagged };
}

/** Non-zero drop reasons, biggest first. */
export function funnelReasons(funnel: DataFunnel): FunnelReason[] {
  return DROP_REASONS.map((reason) => ({ reason, label: DROP_REASON_LABELS[reason], count: funnel.dropped_by_reason[reason] ?? 0 }))
    .filter((entry) => entry.count > 0)
    .sort((a, b) => b.count - a.count);
}

/** What to try next, based on the main reason listings were dropped. */
export function noDataHint(funnel: DataFunnel | null): string {
  if (!funnel || funnel.found === 0) {
    return "No listings were found for the selected districts. Try other districts, a higher listing cap, or a Demo run.";
  }
  const top = funnelReasons(funnel)[0];
  return top ? HINTS[top.reason] : "No listing passed cleaning.";
}
