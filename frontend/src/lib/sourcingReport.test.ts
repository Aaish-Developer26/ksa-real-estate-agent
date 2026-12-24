import { describe, expect, it } from "vitest";

import { parseSourcingReport, sourcingExplanation } from "./sourcingReport";

const LIVE = {
  mode: "live",
  queries: [
    { tool: "search_real_estate", query: "Olaya real estate listings for sale Riyadh", results: 5, error: null },
    { tool: "search_real_estate", query: "Al Malqa real estate", results: 0, error: "MCPServerError: HTTP 401" },
  ],
  tool_calls: 2,
  tool_skips: 0,
  answered_without_tools: false,
  search_errors: 1,
  first_error: "MCPServerError: HTTP 401",
  results_total: 5,
  items_parsed: 5,
  items_kept: 5,
  outcome: "ok",
  reason: null,
};

describe("parseSourcingReport", () => {
  it("accepts a live report", () => {
    const report = parseSourcingReport(LIVE);
    expect(report?.queries).toHaveLength(2);
    expect(report?.queries[1]?.error).toBe("MCPServerError: HTTP 401");
    expect(report?.items_kept).toBe(5);
  });

  it("drops malformed queries and defaults missing numbers to 0", () => {
    const report = parseSourcingReport({ outcome: "no_results", queries: [{ query: "q" }, { nope: 1 }, "x"] });
    expect(report?.queries).toEqual([{ tool: "search", query: "q", results: 0, error: null }]);
    expect(report?.results_total).toBe(0);
    expect(report?.mode).toBe("live");
  });

  it.each([null, undefined, "x", {}, { outcome: "exploded" }])("rejects %s", (value) => {
    expect(parseSourcingReport(value)).toBeNull();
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

  it("explains results the model could not use", () => {
    expect(sourcingExplanation({ ...base, outcome: "no_listings_extracted", results_total: 7 })).toMatch(/returned 7 results/);
  });

  it("tells all-searches-failed apart from a model that would not search", () => {
    const allFailed = { ...base, outcome: "failed" as const, search_errors: 2 };
    expect(sourcingExplanation(allFailed)).toMatch(/Every search failed/);
    const skipped = { ...base, outcome: "failed" as const, queries: [], search_errors: 0, answered_without_tools: true, tool_skips: 2 };
    expect(sourcingExplanation(skipped)).toMatch(/without searching/);
  });
});
