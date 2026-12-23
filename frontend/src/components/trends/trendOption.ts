import type { TooltipComponentFormatterCallbackParams } from "echarts";

import { type ChartTheme, withAlpha } from "../../lib/chartTheme";
import { type LineOption, echarts } from "../../lib/echarts";
import { formatDate, formatDayMonth, formatSar, formatSarCompact } from "../../lib/format";
import type { TrendLine, ValueRange } from "../../lib/trends";

const AREA_TOP_ALPHA = 0.22;
/** Axis ticks stay in full below 10,000 and go compact only on an axis that reaches it. */
const COMPACT_AXIS_FROM = 10_000;

export type TrendVariant = "full" | "mini";

interface TrendOptionConfig {
  variant: TrendVariant;
  /** Fixed y-axis range, shared across small multiples. */
  yRange?: ValueRange;
}

function tooltipFormatter(params: TooltipComponentFormatterCallbackParams): string {
  const p = Array.isArray(params) ? params[0] : params;
  if (p === undefined || !Array.isArray(p.value)) return "";
  const [time, median] = p.value as unknown[];
  if (typeof time !== "number" || typeof median !== "number") return "";
  const marker = typeof p.marker === "string" ? p.marker : "";
  return `<div style="margin-bottom:4px">${formatDate(time)}</div>${marker}<strong>${formatSar(median)}</strong> / m²`;
}

export function buildTrendOption(line: TrendLine, theme: ChartTheme, { variant, yRange }: TrendOptionConfig): LineOption {
  const t = theme.tokens;
  const mini = variant === "mini";
  const peak = yRange?.max ?? Math.max(0, ...line.points.map(([, value]) => value));
  const formatTick = peak >= COMPACT_AXIS_FROM || mini ? formatSarCompact : formatSar;
  const area = new echarts.graphic.LinearGradient(0, 0, 0, 1, [
    { offset: 0, color: withAlpha(t.primary, AREA_TOP_ALPHA) },
    { offset: 1, color: withAlpha(t.primary, 0) },
  ]);
  return {
    grid: mini
      ? { top: 8, right: 8, bottom: 4, left: 4, containLabel: true }
      : { top: 12, right: 16, bottom: 8, left: 8, containLabel: true },
    tooltip: {
      trigger: "axis",
      axisPointer: { type: "line", lineStyle: { color: t.muted, width: 1 } },
      formatter: tooltipFormatter,
      ...(mini ? { confine: true } : {}),
    },
    xAxis: {
      type: "time",
      axisLabel: mini ? { show: false } : { formatter: (value: number) => formatDayMonth(value), hideOverlap: true },
      axisTick: { show: false },
    },
    yAxis: {
      type: "value",
      ...(yRange ? { min: yRange.min, max: yRange.max, interval: yRange.interval } : { scale: true }),
      splitNumber: mini ? 2 : 5,
      axisLine: { show: false },
      axisLabel: { formatter: (value: number) => formatTick(value), fontSize: mini ? 10 : 12 },
      splitLine: { show: true, lineStyle: { color: t.border, width: 1, type: "solid" } },
    },
    series: [
      {
        type: "line",
        name: line.label,
        data: line.points,
        showSymbol: false,
        symbolSize: 8,
        lineStyle: { width: 2, color: t["primary-light"], cap: "round", join: "round" },
        itemStyle: { color: t["primary-light"], borderColor: t.surface, borderWidth: 2 },
        areaStyle: { color: area },
      },
    ],
  };
}
