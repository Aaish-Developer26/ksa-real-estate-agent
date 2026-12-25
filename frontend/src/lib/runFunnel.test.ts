import { describe, expect, it } from "vitest";

import { funnelReasons, noDataHint, parseFunnel } from "./runFunnel";

const RAW = {
  found: 20,
  valid: 0,
  dropped: 20,
  dropped_by_reason: { missing_area: 12, out_of_scope: 5, non_listing_url: 3, missing_price: 0 },
};

describe("parseFunnel", () => {
  it("accepts a funnel and fills missing reasons with 0", () => {
    const funnel = parseFunnel(RAW);
    expect(funnel?.found).toBe(20);
    expect(funnel?.dropped_by_reason.unknown_district).toBe(0);
    expect(funnel?.dropped_by_reason.missing_area).toBe(12);
  });

  it("reads the 6E.3c drop reasons and flagged outliers (0 for older funnels)", () => {
    const funnel = parseFunnel({
      found: 9, valid: 7, dropped: 2, flagged_outliers: 1,
      dropped_by_reason: { implausible_area: 1, implausible_price_per_sqm: 1 },
    });
    expect(funnel?.flagged_outliers).toBe(1);
    expect(funnelReasons(funnel!).map((entry) => entry.label)).toEqual(["Implausible area", "Implausible price / m²"]);
    expect(parseFunnel(RAW)?.flagged_outliers).toBe(0);
  });

  it("explains a run lost to implausible prices", () => {
    const funnel = parseFunnel({ found: 3, valid: 0, dropped: 3, dropped_by_reason: { implausible_price_per_sqm: 3 } });
    expect(noDataHint(funnel)).toMatch(/rent read as a sale price/);
  });

  it.each([null, undefined, "x", { found: "1" }, { found: 1, valid: 1, dropped: 0 }])("rejects %s", (value) => {
    expect(parseFunnel(value)).toBeNull();
  });
});

describe("funnelReasons / noDataHint", () => {
  it("lists only non-zero reasons, biggest first, with labels", () => {
    const funnel = parseFunnel(RAW);
    expect(funnel && funnelReasons(funnel)).toEqual([
      { reason: "missing_area", label: "Missing area", count: 12 },
      { reason: "out_of_scope", label: "Outside selected districts", count: 5 },
      { reason: "non_listing_url", label: "Not a listing page", count: 3 },
    ]);
  });

  it("hints at the main reason, or at sourcing when nothing was found", () => {
    expect(noDataHint(parseFunnel(RAW))).toMatch(/no area/);
    expect(noDataHint(null)).toMatch(/No listings were found/);
    expect(noDataHint(parseFunnel({ ...RAW, found: 0, dropped: 0, dropped_by_reason: {} }))).toMatch(/No listings were found/);
  });
});
