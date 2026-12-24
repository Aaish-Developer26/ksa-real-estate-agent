// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import type { SourcingReport } from "../../api/types";
import { RunSourcing } from "./RunSourcing";

afterEach(cleanup);

const LIVE: SourcingReport = {
  mode: "live",
  queries: [
    { tool: "search_real_estate", query: "Olaya real estate listings for sale Riyadh", results: 0, error: "MCPServerError: HTTP 401" },
    { tool: "search_real_estate", query: "Al Malqa real estate listings for sale Riyadh", results: 0, error: "MCPServerError: HTTP 401" },
  ],
  tool_calls: 2,
  tool_skips: 0,
  answered_without_tools: false,
  search_errors: 2,
  first_error: "MCPServerError: HTTP 401",
  results_total: 0,
  items_parsed: 0,
  items_kept: 0,
  outcome: "failed",
  reason: "All 2 searches failed — first error: MCPServerError: HTTP 401",
};

describe("RunSourcing", () => {
  it("lists every query with its result or error and explains a failure in plain language", () => {
    render(<RunSourcing report={LIVE} />);
    expect(screen.getByText("Olaya real estate listings for sale Riyadh")).toBeTruthy();
    expect(screen.getAllByText("failed")).toHaveLength(2);
    expect(screen.getByRole("alert").textContent).toMatch(/Every search failed/);
    expect(screen.getByText(LIVE.reason!)).toBeTruthy();
  });

  it("shows results per query and no alert when listings were found", () => {
    const ok: SourcingReport = {
      ...LIVE,
      queries: [{ tool: "search_real_estate", query: "Olaya", results: 5, error: null }],
      search_errors: 0, first_error: null, results_total: 5, items_parsed: 5, items_kept: 5, outcome: "ok", reason: null,
    };
    render(<RunSourcing report={ok} />);
    expect(screen.getByText("5 results")).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("explains zero search results as a status, not an error", () => {
    render(<RunSourcing report={{ ...LIVE, queries: [{ ...LIVE.queries[0]!, error: null }], search_errors: 0, outcome: "no_results", reason: "search returned 0 results" }} />);
    expect(screen.getByRole("status").textContent).toMatch(/returned no results/);
    expect(screen.getByText("0 results")).toBeTruthy();
  });

  it("describes demo runs without a query list", () => {
    render(<RunSourcing report={{ ...LIVE, mode: "demo", queries: [], items_parsed: 50, items_kept: 5, outcome: "ok", reason: null }} />);
    expect(screen.getByText(/mock dataset/)).toBeTruthy();
    expect(screen.queryByLabelText("Search queries")).toBeNull();
  });
});
