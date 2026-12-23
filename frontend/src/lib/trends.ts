import type { DistrictPriceSeries, PriceHistoryPoint } from "../api/types";
import { humanize } from "./format";

export const MAX_TREND_PANELS = 8;

/** [bucket start (epoch ms), median SAR/m²]. */
export type TrendPoint = [number, number];

export interface TrendLine {
  id: string;
  label: string;
  points: TrendPoint[];
}

export interface TrendStats {
  /** Epoch ms of the first and latest points in the range. */
  from: number;
  to: number;
  latest: number;
  /** Percent change from the first to the latest point; null if undefined (one point, or first is 0). */
  changePct: number | null;
  high: number;
  low: number;
}

export interface ValueRange {
  min: number;
  max: number;
  /** Tick spacing: a 1/2/5 × 10ⁿ step, so every tick is a round number. */
  interval: number;
}

const RANGE_TICKS = 3;

/** Smallest 1, 2, 5 or 10 × 10ⁿ step that is at least `raw`. */
function niceStep(raw: number): number {
  const magnitude = 10 ** Math.floor(Math.log10(raw));
  const normalized = raw / magnitude;
  const factor = [1, 2, 5, 10].find((f) => normalized <= f) ?? 10;
  return factor * magnitude;
}

/**
 * The `max` districts with the most price samples in the range, then
 * alphabetical so the small-multiples grid has a stable order.
 */
export function pickBusiestSeries(
  series: readonly DistrictPriceSeries[],
  max = MAX_TREND_PANELS,
): DistrictPriceSeries[] {
  const samples = (s: DistrictPriceSeries) => s.points.reduce((sum, point) => sum + point.sample_count, 0);
  return [...series]
    .sort((a, b) => samples(b) - samples(a) || a.district.localeCompare(b.district))
    .slice(0, max)
    .sort((a, b) => a.district.localeCompare(b.district));
}

export function toTrendPoints(points: readonly PriceHistoryPoint[]): TrendPoint[] {
  return points
    .map((point): TrendPoint => [Date.parse(point.bucket), point.median_price_per_sqm])
    .filter(([time]) => Number.isFinite(time))
    .sort((a, b) => a[0] - b[0]);
}

/** One labelled line per input; lines with no points are dropped. */
export function buildTrendLines(inputs: readonly { id: string; points: readonly PriceHistoryPoint[] }[]): TrendLine[] {
  return inputs
    .map(({ id, points }) => ({ id, label: humanize(id), points: toTrendPoints(points) }))
    .filter((line) => line.points.length > 0);
}

export function computeTrendStats(points: readonly TrendPoint[]): TrendStats | null {
  const first = points[0];
  const last = points[points.length - 1];
  if (first === undefined || last === undefined) return null;
  const values = points.map(([, value]) => value);
  const changePct = points.length > 1 && first[1] !== 0 ? ((last[1] - first[1]) / first[1]) * 100 : null;
  return { from: first[0], to: last[0], latest: last[1], changePct, high: Math.max(...values), low: Math.min(...values) };
}

/**
 * One y-axis range shared by every small-multiple panel, snapped to a nice
 * tick step so panels compare honestly and ticks stay round. Null without data.
 */
export function sharedRange(lines: readonly TrendLine[]): ValueRange | null {
  const values = lines.flatMap((line) => line.points.map(([, value]) => value));
  if (values.length === 0) return null;
  const low = Math.min(...values);
  const high = Math.max(...values);
  const interval = niceStep((high - low || Math.abs(high) || 1) / RANGE_TICKS);
  const min = Math.max(0, Math.floor(low / interval) * interval);
  const max = Math.max(Math.ceil(high / interval) * interval, min + interval);
  return { min, max: max === high ? max + interval : max, interval };
}
