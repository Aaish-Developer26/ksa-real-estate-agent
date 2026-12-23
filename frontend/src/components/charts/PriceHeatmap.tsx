import ReactEChartsCore from "echarts-for-react/esm/core";
import { useMemo } from "react";

import type { HeatmapResponse } from "../../api/types";
import { getChartTheme } from "../../lib/chartTheme";
import { echarts } from "../../lib/echarts";
import { formatSar, humanize } from "../../lib/format";
import { toHeatmapSeries } from "../../lib/heatmap";
import { buildHeatmapOption } from "./heatmapOption";

const ROW_HEIGHT_PX = 40;
const CHROME_HEIGHT_PX = 96;
const MIN_HEIGHT_PX = 260;

interface PriceHeatmapProps {
  data: HeatmapResponse;
}

/** Median SAR/m² by district × property type. Presentational: no fetching. */
export function PriceHeatmap({ data }: PriceHeatmapProps) {
  const series = useMemo(() => toHeatmapSeries(data), [data]);
  const theme = getChartTheme();
  const option = useMemo(() => buildHeatmapOption(series, theme), [series, theme]);
  const height = Math.max(MIN_HEIGHT_PX, series.districts.length * ROW_HEIGHT_PX + CHROME_HEIGHT_PX);

  return (
    <figure>
      <div role="img" aria-label="Heatmap of median price per m² by district and property type">
        <ReactEChartsCore echarts={echarts} option={option} theme={theme.echarts} style={{ height }} notMerge />
      </div>
      <table className="sr-only">
        <caption>Median price per m² by district and property type</caption>
        <thead>
          <tr>
            <th scope="col">District</th>
            <th scope="col">Property type</th>
            <th scope="col">Median price per m²</th>
            <th scope="col">Listings</th>
          </tr>
        </thead>
        <tbody>
          {data.cells.map((cell) => (
            <tr key={`${cell.district}:${cell.property_type}`}>
              <td>{humanize(cell.district)}</td>
              <td>{humanize(cell.property_type)}</td>
              <td>{formatSar(cell.median_price_per_sqm)}</td>
              <td>{cell.listing_count}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </figure>
  );
}
