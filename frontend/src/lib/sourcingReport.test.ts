import { describe, expect, it } from "vitest";

import { SOURCING_DROP_LABELS, parseSourcingReport, portalRows, portalTotals, sourcingDrops, sourcingExplanation } from "./sourcingReport";

const LIVE = {
  mode: "live",
  query_budget: 16,
  queries_used: 3,
  queries: [
    { district: "Olaya", query: 'site:bayut.sa "Olaya" Riyadh apartment for sale', results: 20, single_listings: 12, kept: 4, error: null },
    { district: "Olaya", query: 'site:bayut.sa "Olaya" Riyadh villa for sale', results: 0, single_listings: 0, kept: 0, error: "MCPServerError: HTTP 429" },
  ],
  portals: {
    other: { results: 2, single_listings: 1, with_price: 0, with_area: 1, with_both: 0, kept: 0 },
    bayut: { results: 20, single_listings: 12, with_price: 12, with_area: 8, with_both: 8, kept: 4 },
    wasalt: { results: 0, single_listings: 0, with_price: 0, with_area: 0, with_both: 0, kept: 0 },
  },
  dropped: { not_single_listing: 9, missing_area: 1, sqft_suspect: 3, over_cap: 4, duplicate: 0 },
  search_errors: 1,
  first_error: "MCPServerError: HTTP 429",
  results_total: 22,
  items_kept: 4,
  llm_calls: 0,
  outcome: "ok",
  reason: null,
};

describe("parseSourcingReport", () => {
  it("accepts a live report with portals and drops", () => {
    const report = parseSourcingReport(LIVE);
    expect(report?.queries).toHaveLength(2);
    expect(report?.queries[0]?.single_listings).toBe(12);
    expect(report?.portals.bayut?.with_both).toBe(8);
    expect(report?.dropped.sqft_suspect).toBe(3);
    expect(report?.queries_used).toBe(3);
  });

  it("replays older (6E.3a) reports", () => {
    const report = parseSourcingReport({ outcome: "no_listings_extracted", queries: [{ query: "q", results: 5 }], results_total: 5 });
    expect(report?.outcome).toBe("no_usable_listings");
    expect(report?.queries).toEqual([{ district: "", query: "q", results: 5, single_listings: 0, kept: 0, error: null }]);
    expect(report?.portals).toEqual({});
    expect(report?.queries_used).toBe(1);
  });

  it.each([null, undefined, "x", {}, { outcome: "exploded" }, []])("rejects %s", (value) => {
    expect(parseSourcingReport(value)).toBeNull();
  });
});

describe("portal rows, totals and drops", () => {
  const report = parseSourcingReport(LIVE)!;

  it("lists portals with results, known portals first", () => {
    expect(portalRows(report).map((row) => row.label)).toEqual(["Bayut", "Other sites"]);
  });

  it("sums portals", () => {
    expect(portalTotals(report)).toEqual({ results: 22, single_listings: 13, with_price: 12, with_area: 9, with_both: 8, kept: 4 });
  });

  it("lists non-zero drops biggest first with labels", () => {
    expect(sourcingDrops(report).map((drop) => [drop.reason, drop.count])).toEqual([
      ["not_single_listing", 9],
      ["over_cap", 4],
      ["sqft_suspect", 3],
      ["missing_area", 1],
    ]);
    expect(sourcingDrops(report)[2]?.label).toBe("Area only in sqft (not trusted)");
  });
});

describe("sourcingExplanation", () => {
  const base = parseSourcingReport(LIVE)!;

  it("says nothing when listings were found", () => {
    expect(sourcingExplanation(base)).toBeNull();
  });

  it("explains zero results, demo and live", () => {
    expect(sourcingExplanation({ ...base, outcome: "no_results" })).toMatch(/returned no results/);
    expect(sourcingExplanation({ ...base, mode: "demo", outcome: "no_results" })).toMatch(/demo dataset/);
  });

  it("names the main reason when nothing was usable", () => {
    const text = sourcingExplanation({ ...base, outcome: "no_usable_listings" });
    expect(text).toMatch(/returned 22 results/);
    expect(text).toMatch(/not a single-listing page/);
  });

  it("explains a run where every search failed", () => {
    expect(sourcingExplanation({ ...base, outcome: "failed", search_errors: 2 })).toMatch(/Every search failed/);
    expect(sourcingExplanation({ ...base, outcome: "failed", search_errors: 0 })).toMatch(/Sourcing failed/);
  });
});

describe("6E.3d drop labels", () => {
  it("labels results outside Riyadh", () => {
    expect(SOURCING_DROP_LABELS.not_riyadh).toBe("Not in Riyadh (same name elsewhere)");
  });
});
