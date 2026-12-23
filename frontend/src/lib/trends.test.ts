import { describe, expect, it } from "vitest";

import type { DistrictPriceSeries, PriceHistoryPoint } from "../api/types";
import { buildTrendLines, computeTrendStats, pickBusiestSeries, sharedRange, toTrendPoints } from "./trends";

const DAY1 = "2026-10-01T00:00:00Z";
const DAY2 = "2026-10-02T00:00:00Z";
const DAY3 = "2026-10-03T00:00:00Z";

function points(rows: [string, number, number?][]): PriceHistoryPoint[] {
  return rows.map(([bucket, median, samples = 3]) => ({ bucket, median_price_per_sqm: median, sample_count: samples }));
}

describe("toTrendPoints / buildTrendLines", () => {
  it("converts buckets to sorted [epochMs, median] points", () => {
    expect(toTrendPoints(points([[DAY2, 9100], [DAY1, 9000]]))).toEqual([
      [Date.parse(DAY1), 9000],
      [Date.parse(DAY2), 9100],
    ]);
  });

  it("builds one labelled line per district and drops empty ones", () => {
    const lines = buildTrendLines([
      { id: "Al_Malqa", points: points([[DAY1, 7200]]) },
      { id: "KAFD", points: [] },
    ]);
    expect(lines).toEqual([{ id: "Al_Malqa", label: "Al Malqa", points: [[Date.parse(DAY1), 7200]] }]);
  });

  it("returns no lines for empty data", () => {
    expect(buildTrendLines([])).toEqual([]);
  });
});

describe("computeTrendStats", () => {
  it("returns null for empty data", () => {
    expect(computeTrendStats([])).toBeNull();
  });

  it("has no change % for a single point", () => {
    expect(computeTrendStats([[1, 9000]])).toEqual({ from: 1, to: 1, latest: 9000, changePct: null, high: 9000, low: 9000 });
  });

  it("computes latest, change % over the range, high and low", () => {
    const stats = computeTrendStats(toTrendPoints(points([[DAY1, 8000], [DAY2, 9500], [DAY3, 8800]])));
    expect(stats).toMatchObject({ from: Date.parse(DAY1), to: Date.parse(DAY3), latest: 8800, high: 9500, low: 8000 });
    expect(stats?.changePct).toBeCloseTo(10, 10);
  });

  it("reports negative change and guards a zero starting value", () => {
    expect(computeTrendStats([[1, 10000], [2, 9000]])?.changePct).toBeCloseTo(-10, 10);
    expect(computeTrendStats([[1, 0], [2, 9000]])?.changePct).toBeNull();
  });
});

describe("pickBusiestSeries", () => {
  it("keeps the districts with most samples, capped, in alphabetical order", () => {
    const series: DistrictPriceSeries[] = [
      { district: "Olaya", points: points([[DAY1, 9500, 9]]) },
      { district: "KAFD", points: points([[DAY1, 14000, 1], [DAY2, 14100, 2]]) },
      { district: "Al_Malqa", points: points([[DAY1, 7200, 9]]) },
      { district: "Al_Shifa", points: points([[DAY1, 3600, 1]]) },
    ];
    expect(pickBusiestSeries(series, 3).map((s) => s.district)).toEqual(["Al_Malqa", "KAFD", "Olaya"]);
  });

  it("returns nothing for no series", () => {
    expect(pickBusiestSeries([])).toEqual([]);
  });
});

describe("sharedRange", () => {
  it("is null without data", () => {
    expect(sharedRange([])).toBeNull();
  });

  it("spans every line on round ticks", () => {
    const lines = buildTrendLines([
      { id: "Al_Shifa", points: points([[DAY1, 3600], [DAY2, 3650]]) },
      { id: "KAFD", points: points([[DAY1, 14000], [DAY2, 14120]]) },
    ]);
    expect(sharedRange(lines)).toEqual({ min: 0, max: 15000, interval: 5000 });
  });

  it("never lets the top tick sit exactly on the highest value", () => {
    const lines = buildTrendLines([{ id: "Olaya", points: points([[DAY1, 9000], [DAY2, 10000]]) }]);
    const range = sharedRange(lines);
    expect(range?.max).toBeGreaterThan(10000);
    expect(((range?.max ?? 0) - (range?.min ?? 0)) % (range?.interval ?? 1)).toBe(0);
  });

  it("still opens a range around a single flat value", () => {
    const range = sharedRange(buildTrendLines([{ id: "Olaya", points: points([[DAY1, 9500]]) }]));
    expect(range?.min).toBeLessThan(9500);
    expect(range?.max).toBeGreaterThan(9500);
  });
});
