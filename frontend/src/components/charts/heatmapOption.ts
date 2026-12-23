import type { TooltipComponentFormatterCallbackParams } from "echarts";

import type { ChartTheme } from "../../lib/chartTheme";
import { type HeatmapOption, echarts } from "../../lib/echarts";
import { formatInteger, formatSar, formatSarCompact, humanize } from "../../lib/format";
import type { HeatmapSeries } from "../../lib/heatmap";

const VALUE_SERIES = 0;
const CELL_GAP_PX = 2;

function tooltipFormatter(series: HeatmapSeries) {
  const encode = echarts.format.encodeHTML;
  return (params: TooltipComponentFormatterCallbackParams): string => {
    const p = Array.isArray(params) ? params[0] : params;
    if (p === undefined) return "";
    const isValue = p.seriesIndex === VALUE_SERIES;
    const point = isValue ? series.values[p.dataIndex] : series.empty[p.dataIndex];
    if (point === undefined) return "";
    const district = encode(humanize(series.districts[point[1]] ?? ""));
    const type = encode(humanize(series.propertyTypes[point[0]] ?? ""));
    const header = `<strong>${district}</strong> · ${type}`;
    if (!isValue) return `${header}<br/>No listings`;
    const count = series.listingCounts[p.dataIndex] ?? 0;
    const median = formatSar(series.values[p.dataIndex]?.[2] ?? null);
    return `${header}<br/>Median ${median} / m²<br/>${formatInteger(count)} listing${count === 1 ? "" : "s"}`;
  };
}

export function buildHeatmapOption(series: HeatmapSeries, theme: ChartTheme): HeatmapOption {
  const t = theme.tokens;
  const cellStyle = { borderColor: t.surface, borderWidth: CELL_GAP_PX, borderRadius: 4 };
  return {
    grid: { top: 4, right: 8, bottom: 64, left: 8, containLabel: true },
    tooltip: { trigger: "item", formatter: tooltipFormatter(series) },
    xAxis: { type: "category", data: series.propertyTypes.map(humanize), axisLabel: { interval: 0 } },
    yAxis: { type: "category", data: series.districts.map(humanize), inverse: true },
    visualMap: [
      {
        type: "continuous",
        seriesIndex: VALUE_SERIES,
        min: series.min,
        max: series.max,
        orient: "horizontal",
        left: "center",
        bottom: 0,
        itemWidth: 10,
        itemHeight: 180,
        text: [formatSarCompact(series.max), formatSarCompact(series.min)],
        formatter: (value: unknown) => (typeof value === "number" ? formatSarCompact(value) : ""),
        inRange: { color: theme.sequentialRamp },
      },
      // Heatmap series require a visualMap; this one paints every empty cell surface-2.
      { type: "continuous", seriesIndex: 1, show: false, min: 0, max: 1, inRange: { color: [t["surface-2"], t["surface-2"]] } },
    ],
    series: [
      {
        type: "heatmap",
        name: "Median price / m²",
        data: series.values,
        itemStyle: cellStyle,
        emphasis: { itemStyle: { borderColor: t["primary-light"] } },
      },
      {
        type: "heatmap",
        name: "No data",
        data: series.empty.map(([x, y]) => [x, y, 0]),
        itemStyle: cellStyle,
        emphasis: { disabled: true },
      },
    ],
  };
}
