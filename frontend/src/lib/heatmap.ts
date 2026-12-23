import type { HeatmapResponse } from "../api/types";

/** [xIndex (property type), yIndex (district), median SAR/m²]. */
export type HeatmapValuePoint = [number, number, number];
/** [xIndex, yIndex] of a (district, property type) pair with no listings. */
export type HeatmapEmptyPoint = [number, number];

export interface HeatmapSeries {
  propertyTypes: string[];
  districts: string[];
  values: HeatmapValuePoint[];
  /** Parallel to `values`: listing count behind each median. */
  listingCounts: number[];
  empty: HeatmapEmptyPoint[];
  /** Colour-scale domain; `max > min` is guaranteed so the scale never collapses. */
  min: number;
  max: number;
}

function uniqueSorted(values: readonly string[]): string[] {
  return [...new Set(values)].sort((a, b) => a.localeCompare(b));
}

/**
 * Converts API heatmap rows into ECharts heatmap series data.
 * Every (district, type) pair without a row becomes an `empty` point,
 * so missing data is drawn as "no data" rather than as zero.
 */
export function toHeatmapSeries(response: HeatmapResponse): HeatmapSeries {
  const propertyTypes = uniqueSorted([
    ...response.property_types,
    ...response.cells.map((c) => c.property_type),
  ]);
  const districts = uniqueSorted([...response.districts, ...response.cells.map((c) => c.district)]);
  const xIndex = new Map(propertyTypes.map((type, i) => [type, i]));
  const yIndex = new Map(districts.map((district, i) => [district, i]));

  const values: HeatmapValuePoint[] = [];
  const listingCounts: number[] = [];
  const filled = new Set<string>();
  for (const cell of response.cells) {
    const x = xIndex.get(cell.property_type) ?? 0;
    const y = yIndex.get(cell.district) ?? 0;
    values.push([x, y, cell.median_price_per_sqm]);
    listingCounts.push(cell.listing_count);
    filled.add(`${x}:${y}`);
  }

  const empty: HeatmapEmptyPoint[] = [];
  districts.forEach((_, y) =>
    propertyTypes.forEach((_, x) => {
      if (!filled.has(`${x}:${y}`)) empty.push([x, y]);
    }),
  );

  const medians = values.map(([, , median]) => median);
  const min = medians.length > 0 ? Math.min(...medians) : 0;
  const max = medians.length > 0 ? Math.max(...medians) : 0;
  return { propertyTypes, districts, values, listingCounts, empty, min, max: max > min ? max : min + 1 };
}
