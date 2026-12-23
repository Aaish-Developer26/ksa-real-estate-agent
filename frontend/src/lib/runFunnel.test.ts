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
