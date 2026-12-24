import type { SourcingOutcome, SourcingQuery, SourcingReport } from "../api/types";

const OUTCOMES: readonly SourcingOutcome[] = ["ok", "no_results", "no_listings_extracted", "failed"];

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

const num = (value: unknown): number => (typeof value === "number" && Number.isFinite(value) ? value : 0);
const str = (value: unknown): string | null => (typeof value === "string" && value ? value : null);

function parseQuery(value: unknown): SourcingQuery | null {
  if (!isRecord(value) || typeof value.query !== "string") return null;
  return { tool: str(value.tool) ?? "search", query: value.query, results: num(value.results), error: str(value.error) };
}

/** Validates the sourcing report from an event payload (unknown shape → null). */
export function parseSourcingReport(value: unknown): SourcingReport | null {
  if (!isRecord(value) || !OUTCOMES.includes(value.outcome as SourcingOutcome)) return null;
  const queries = Array.isArray(value.queries)
    ? value.queries.map(parseQuery).filter((query): query is SourcingQuery => query !== null)
    : [];
  return {
    mode: value.mode === "demo" ? "demo" : "live",
    queries,
    tool_calls: num(value.tool_calls),
    tool_skips: num(value.tool_skips),
    answered_without_tools: value.answered_without_tools === true,
    search_errors: num(value.search_errors),
    first_error: str(value.first_error),
    results_total: num(value.results_total),
    items_parsed: num(value.items_parsed),
    items_kept: num(value.items_kept),
    outcome: value.outcome as SourcingOutcome,
    reason: str(value.reason),
  };
}

/** One plain-language sentence on why sourcing came back empty or failed; null when it found listings. */
export function sourcingExplanation(report: SourcingReport): string | null {
  switch (report.outcome) {
    case "ok":
      return null;
    case "no_results":
      return report.mode === "demo"
        ? "The demo dataset has no listings for the selected districts."
        : "The searches ran but returned no results, so there was nothing to extract. Try other districts or a Demo run.";
    case "no_listings_extracted":
      return `The searches returned ${report.results_total} results, but the model found no listings in them.`;
    case "failed":
      if (report.search_errors > 0 && report.search_errors === report.queries.length) {
        return "Every search failed, so no listings could be found. Check the Brave Search key and quota.";
      }
      if (report.answered_without_tools) {
        return "The model answered without searching, even after being asked to use the search tool.";
      }
      return "Sourcing failed before any listings were found.";
  }
}
