import { useMemo } from "react";

import { usePriceHistory } from "../api/hooks";
import type { QueryLike } from "../api/queryLike";
import type { DataMode } from "../api/types";
import { type TrendLine, type TrendPoint, buildTrendLines, pickBusiestSeries, toTrendPoints } from "../lib/trends";

const BUCKET = "1d";

export interface TrendData {
  /** Points behind the stat row: the selected district, or the all-district market median. */
  statsPoints: QueryLike<TrendPoint[]>;
  /** The selected district's line, or one line per busiest district (max 8) for small multiples. */
  lines: QueryLike<TrendLine[]>;
}

function withData<T>(query: QueryLike<unknown>, data: T | undefined): QueryLike<T> {
  return { data, error: query.error, isPending: query.isPending, isFetching: query.isFetching, refetch: query.refetch };
}

/** `district === ""` means all districts. At most two requests: market/district series + grouped series. */
export function useTrendData(district: string, days: number, mode: DataMode): TrendData {
  const allMode = district === "";
  const single = usePriceHistory({ data_mode: mode, days, bucket: BUCKET, ...(district ? { district } : {}) });
  const grouped = usePriceHistory({ data_mode: mode, days, bucket: BUCKET, group_by: "district" }, { enabled: allMode });

  const statsData = useMemo(() => (single.data ? toTrendPoints(single.data.points) : undefined), [single.data]);
  const singleLines = useMemo(
    () => (single.data ? buildTrendLines([{ id: district, points: single.data.points }]) : undefined),
    [single.data, district],
  );
  const groupedLines = useMemo(
    () =>
      grouped.data
        ? buildTrendLines(pickBusiestSeries(grouped.data.series).map((s) => ({ id: s.district, points: s.points })))
        : undefined,
    [grouped.data],
  );

  return {
    statsPoints: withData(single, statsData),
    lines: allMode ? withData(grouped, groupedLines) : withData(single, singleLines),
  };
}
