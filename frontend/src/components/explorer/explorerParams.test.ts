import { describe, expect, it } from "vitest";

import { parseParams } from "../../lib/queryParams";
import { EXPLORER_SCHEMA, hasActiveFilters, toListingsParams } from "./explorerParams";

const parse = (search: string) => parseParams(EXPLORER_SCHEMA, new URLSearchParams(search));

describe("explorer URL state", () => {
  it("maps filters to API params and leaves defaults out", () => {
    expect(toListingsParams(parse(""), "live")).toEqual({ data_mode: "live", limit: 10, offset: 0 });
    expect(toListingsParams(parse("district=Olaya&type=villa&undervalued=true&minDiscount=25&size=25&page=3"), "demo")).toEqual({
      data_mode: "demo",
      limit: 25,
      offset: 50,
      district: "Olaya",
      property_type: "villa",
      undervalued_only: true,
      min_discount_pct: 25,
    });
  });

  it("keeps the drawer listing in the URL state but never sends it to /listings", () => {
    const state = parse("listing=RYD-0001&district=KAFD");
    expect(state.listing).toBe("RYD-0001");
    expect(toListingsParams(state, "live")).not.toHaveProperty("listing");
    expect(hasActiveFilters(parse("listing=RYD-0001"))).toBe(false);
  });

  it("clamps the page so the offset stays within the backend cap", () => {
    expect(toListingsParams(parse("size=25&page=999"), "all").offset).toBe(10_000);
  });
});
