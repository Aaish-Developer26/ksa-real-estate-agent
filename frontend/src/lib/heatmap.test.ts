import { describe, expect, it } from "vitest";

import type { HeatmapResponse } from "../api/types";
import { toHeatmapSeries } from "./heatmap";

const RESPONSE: HeatmapResponse = {
  cells: [
    { district: "Olaya", property_type: "villa", median_price_per_sqm: 9500, listing_count: 4 },
    { district: "KAFD", property_type: "apartment", median_price_per_sqm: 14000, listing_count: 2 },
    { district: "Olaya", property_type: "apartment", median_price_per_sqm: 11000, listing_count: 6 },
  ],
  districts: ["KAFD", "Olaya"],
  property_types: ["apartment", "villa"],
};

describe("toHeatmapSeries", () => {
  it("maps rows onto sorted axes as [x, y, median] with parallel listing counts", () => {
    const series = toHeatmapSeries(RESPONSE);

    expect(series.propertyTypes).toEqual(["apartment", "villa"]);
    expect(series.districts).toEqual(["KAFD", "Olaya"]);
    expect(series.values).toEqual([
      [1, 1, 9500],
      [0, 0, 14000],
      [0, 1, 11000],
    ]);
    expect(series.listingCounts).toEqual([4, 2, 6]);
    expect(series.min).toBe(9500);
    expect(series.max).toBe(14000);
  });

  it("emits missing (district, type) pairs as empty cells, never as zero values", () => {
    const series = toHeatmapSeries(RESPONSE);

    // KAFD has no villa row → x=1 (villa), y=0 (KAFD).
    expect(series.empty).toEqual([[1, 0]]);
    expect(series.values.some(([, , median]) => median === 0)).toBe(false);
    expect(series.values.length + series.empty.length).toBe(
      series.districts.length * series.propertyTypes.length,
    );
  });

  it("adds axis labels that only appear in cells", () => {
    const series = toHeatmapSeries({
      cells: [{ district: "Al_Malqa", property_type: "land", median_price_per_sqm: 3000, listing_count: 1 }],
      districts: [],
      property_types: [],
    });

    expect(series.districts).toEqual(["Al_Malqa"]);
    expect(series.propertyTypes).toEqual(["land"]);
    expect(series.empty).toEqual([]);
  });

  it("keeps a non-degenerate colour domain for a single value or no data", () => {
    const single = toHeatmapSeries({
      cells: [{ district: "Olaya", property_type: "villa", median_price_per_sqm: 9500, listing_count: 1 }],
      districts: ["Olaya"],
      property_types: ["villa"],
    });
    expect(single.max).toBeGreaterThan(single.min);

    const empty = toHeatmapSeries({ cells: [], districts: [], property_types: [] });
    expect(empty.values).toEqual([]);
    expect(empty.empty).toEqual([]);
    expect(empty.max).toBeGreaterThan(empty.min);
  });
});
