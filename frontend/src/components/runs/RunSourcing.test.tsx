// @vitest-environment jsdom
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import type { SourcingReport } from "../../api/types";
import { RunSourcing } from "./RunSourcing";

afterEach(cleanup);

const LIVE: SourcingReport = {
  mode: "live",
  query_budget: 16,
  queries_used: 2,
  queries: [
    { district: "Olaya", query: 'site:bayut.sa "Olaya" Riyadh apartment for sale', results: 20, single_listings: 12, kept: 5, error: null },
    { district: "Al_Malqa", query: 'site:bayut.sa "Al Malqa" Riyadh apartment for sale', results: 0, single_listings: 0, kept: 0, error: "MCPServerError: HTTP 429" },
  ],
  portals: {
    bayut: { results: 20, single_listings: 12, with_price: 12, with_area: 9, with_both: 9, kept: 5 },
    propertyfinder: { results: 4, single_listings: 1, with_price: 1, with_area: 1, with_both: 1, kept: 0 },
  },
  dropped: { not_single_listing: 11, sqft_suspect: 3, over_cap: 4 },
  search_errors: 1,
  first_error: "MCPServerError: HTTP 429",
  results_total: 24,
  items_parsed: 0,
  items_kept: 5,
  llm_calls: 0,
  outcome: "ok",
  reason: null,
};

describe("RunSourcing", () => {
  it("shows per-portal counts with a total row", () => {
    render(<RunSourcing report={LIVE} />);
    const table = screen.getByRole("table", { name: "Results per portal" });
    const bayut = within(table).getByRole("row", { name: /Bayut/ });
    expect(within(bayut).getAllByRole("cell").map((cell) => cell.textContent)).toEqual(["20", "12", "12", "9", "9", "5"]);
    const total = within(table).getByRole("row", { name: /Total/ });
    expect(within(total).getAllByRole("cell").map((cell) => cell.textContent)).toEqual(["24", "13", "13", "10", "10", "5"]);
    expect(screen.getByText("2 / 16")).toBeTruthy();
  });

  it("lists drop reasons and queries with their errors", () => {
    render(<RunSourcing report={LIVE} />);
    const drops = screen.getByRole("list", { name: "Not kept, by reason" });
    expect(drops.textContent).toMatch(/Not a single-listing page: 11/);
    expect(drops.textContent).toMatch(/Area only in sqft \(not trusted\): 3/);
    expect(screen.getByText("20 results · 12 single · 5 kept")).toBeTruthy();
    expect(screen.getByText("MCPServerError: HTTP 429")).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("explains an empty result in plain language", () => {
    render(<RunSourcing report={{ ...LIVE, items_kept: 0, outcome: "no_usable_listings", reason: "searches returned 24 results, but none…" }} />);
    expect(screen.getByRole("status").textContent).toMatch(/none was a single listing with a price and an area/);
    expect(screen.getByText("searches returned 24 results, but none…")).toBeTruthy();
  });

  it("explains a failure as an alert", () => {
    render(<RunSourcing report={{ ...LIVE, search_errors: 2, outcome: "failed", reason: "All 2 searches failed" }} />);
    expect(screen.getByRole("alert").textContent).toMatch(/Every search failed/);
  });

  it("describes demo runs without portals or queries", () => {
    render(<RunSourcing report={{ ...LIVE, mode: "demo", queries: [], portals: {}, items_parsed: 50, items_kept: 5 }} />);
    expect(screen.getByText(/mock dataset/)).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
  });
});
