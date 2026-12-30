import type { SourcingOutcome, SourcingPortalStats, SourcingQuery, SourcingReport } from "../api/types";

const OUTCOMES: readonly SourcingOutcome[] = ["ok", "no_results", "no_usable_listings", "failed"];

/** Display order and labels; unknown portals/reasons are shown with their raw name. */
export const PORTAL_LABELS: Record<string, string> = {
  bayut: "Bayut",
  propertyfinder: "Property Finder",
  aqar: "Aqar",
  wasalt: "Wasalt",
  other: "Other sites",
};

export const SOURCING_DROP_LABELS: Record<string, string> = {
  not_single_listing: "Not a single-listing page",
  missing_price: "No price in title/snippet",
  missing_area: "No area in title/snippet",
  sqft_suspect: "Area only in sqft (not trusted)",
  not_riyadh: "Not in Riyadh (same name elsewhere)",
  unknown_district: "District not recognised",
  out_of_scope: "Outside selected districts",
  duplicate: "Duplicate listing",
  over_cap: "Over the per-district cap",
};

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

const num = (value: unknown): number => (typeof value === "number" && Number.isFinite(value) ? value : 0);
const str = (value: unknown): string | null => (typeof value === "string" && value ? value : null);

function parseQuery(value: unknown): SourcingQuery | null {
  if (!isRecord(value) || typeof value.query !== "string") return null;
  return {
    district: str(value.district) ?? "",
    query: value.query,
    results: num(value.results),
    single_listings: num(value.single_listings),
    kept: num(value.kept),
    error: str(value.error),
  };
}

function parsePortals(value: unknown): Record<string, SourcingPortalStats> {
  if (!isRecord(value)) return {};
  const entries = Object.entries(value)
    .filter((entry): entry is [string, Record<string, unknown>] => isRecord(entry[1]))
    .map(([name, stats]) => [
      name,
      {
        results: num(stats.results),
        single_listings: num(stats.single_listings),
        with_price: num(stats.with_price),
        with_area: num(stats.with_area),
        with_both: num(stats.with_both),
        kept: num(stats.kept),
      },
    ]);
  return Object.fromEntries(entries) as Record<string, SourcingPortalStats>;
}

function parseCounts(value: unknown): Record<string, number> {
  if (!isRecord(value)) return {};
  return Object.fromEntries(Object.entries(value).map(([key, count]) => [key, num(count)]));
}

/** Older reports (Phase 6E.3a, LLM-driven sourcing) used "no_listings_extracted". */
function parseOutcome(value: unknown): SourcingOutcome | null {
  if (value === "no_listings_extracted") return "no_usable_listings";
  return OUTCOMES.includes(value as SourcingOutcome) ? (value as SourcingOutcome) : null;
}

/** Validates the sourcing report from an event payload (unknown shape → null). */
export function parseSourcingReport(value: unknown): SourcingReport | null {
  if (!isRecord(value)) return null;
  const outcome = parseOutcome(value.outcome);
  if (!outcome) return null;
  const queries = Array.isArray(value.queries)
    ? value.queries.map(parseQuery).filter((query): query is SourcingQuery => query !== null)
    : [];
  return {
    mode: value.mode === "demo" ? "demo" : "live",
    queries,
    query_budget: num(value.query_budget),
    queries_used: typeof value.queries_used === "number" ? value.queries_used : queries.length,
    portals: parsePortals(value.portals),
    dropped: parseCounts(value.dropped),
    search_errors: num(value.search_errors),
    first_error: str(value.first_error),
    results_total: num(value.results_total),
    items_parsed: num(value.items_parsed),
    items_kept: num(value.items_kept),
    llm_calls: num(value.llm_calls),
    outcome,
    reason: str(value.reason),
  };
}

export interface PortalRow extends SourcingPortalStats {
  portal: string;
  label: string;
}

/** Portals with any results, in display order (known portals first). */
export function portalRows(report: SourcingReport): PortalRow[] {
  const order = Object.keys(PORTAL_LABELS);
  return Object.entries(report.portals)
    .filter(([, stats]) => stats.results > 0)
    .sort(([a], [b]) => (order.indexOf(a) + 1 || 99) - (order.indexOf(b) + 1 || 99))
    .map(([portal, stats]) => ({ portal, label: PORTAL_LABELS[portal] ?? portal, ...stats }));
}

export interface DropRow {
  reason: string;
  label: string;
  count: number;
}

/** Non-zero drop reasons, biggest first. */
export function sourcingDrops(report: SourcingReport): DropRow[] {
  return Object.entries(report.dropped)
    .filter(([, count]) => count > 0)
    .sort(([, a], [, b]) => b - a)
    .map(([reason, count]) => ({ reason, label: SOURCING_DROP_LABELS[reason] ?? reason, count }));
}

/** Totals across portals. */
export function portalTotals(report: SourcingReport): SourcingPortalStats {
  return Object.values(report.portals).reduce(
    (sum, stats) => ({
      results: sum.results + stats.results,
      single_listings: sum.single_listings + stats.single_listings,
      with_price: sum.with_price + stats.with_price,
      with_area: sum.with_area + stats.with_area,
      with_both: sum.with_both + stats.with_both,
      kept: sum.kept + stats.kept,
    }),
    { results: 0, single_listings: 0, with_price: 0, with_area: 0, with_both: 0, kept: 0 },
  );
}

/** One plain-language sentence on why sourcing came back empty or failed; null when it found listings. */
export function sourcingExplanation(report: SourcingReport): string | null {
  switch (report.outcome) {
    case "ok":
      return null;
    case "no_results":
      return report.mode === "demo"
        ? "The demo dataset has no listings for the selected districts."
        : "The searches ran but returned no results. Try other districts or a Demo run.";
    case "no_usable_listings": {
      const top = sourcingDrops(report)[0];
      const why = top ? ` Most were dropped as: ${top.label.toLowerCase()}.` : "";
      return `The searches returned ${report.results_total} results, but none was a single listing with a price and an area in the selected districts.${why}`;
    }
    case "failed":
      if (report.search_errors > 0 && report.search_errors === report.queries.length) {
        return "Every search failed, so no listings could be found. Check the Brave Search key and quota.";
      }
      return "Sourcing failed before any listings were found.";
  }
}
