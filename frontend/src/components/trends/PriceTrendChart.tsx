import ReactEChartsCore from "echarts-for-react/esm/core";
import { useMemo } from "react";

import { getChartTheme } from "../../lib/chartTheme";
import { echarts } from "../../lib/echarts";
import { formatSar } from "../../lib/format";
import type { TrendLine, ValueRange } from "../../lib/trends";
import { type TrendVariant, buildTrendOption } from "./trendOption";

const HEIGHT_PX: Record<TrendVariant, number> = { full: 360, mini: 132 };

interface PriceTrendChartProps {
  line: TrendLine;
  variant?: TrendVariant;
  yRange?: ValueRange;
}

/** Median SAR/m² line for one district (or the market). Presentational: no fetching. */
export function PriceTrendChart({ line, variant = "full", yRange }: PriceTrendChartProps) {
  const theme = getChartTheme();
  const option = useMemo(
    () => buildTrendOption(line, theme, { variant, ...(yRange ? { yRange } : {}) }),
    [line, theme, variant, yRange],
  );
  const latest = formatSar(line.points[line.points.length - 1]?.[1] ?? null);
  return (
    <div role="img" aria-label={`${line.label}: median price per m² over time, latest ${latest}`}>
      <ReactEChartsCore echarts={echarts} option={option} theme={theme.echarts} style={{ height: HEIGHT_PX[variant] }} notMerge />
    </div>
  );
}
