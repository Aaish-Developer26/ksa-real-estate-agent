import type { DataMode } from "../api/types";
import { enumParam } from "./queryParams";

export const DATA_MODES = ["live", "demo", "all"] as const satisfies readonly DataMode[];
export const DEFAULT_DATA_MODE: DataMode = "live";

/** URL search param `mode` (default live, which is left out of the URL). */
export const DATA_MODE_SCHEMA = { mode: enumParam(DATA_MODES, DEFAULT_DATA_MODE) };

export const DATA_MODE_LABELS: Record<DataMode, string> = { live: "Live", demo: "Demo", all: "All" };

/**
 * Adds the data mode to an in-app link so navigation keeps it.
 * `withDataMode("/explorer?undervalued=true", "demo")` → "/explorer?undervalued=true&mode=demo".
 */
export function withDataMode(path: string, mode: DataMode): string {
  const [pathname = "", query = ""] = path.split("?", 2);
  const params = new URLSearchParams(query);
  if (mode === DEFAULT_DATA_MODE) params.delete("mode");
  else params.set("mode", mode);
  const search = params.toString();
  return search ? `${pathname}?${search}` : pathname;
}

/** The analytics mode that shows a run's own data. */
export function modeOfRun(useMockData: boolean): DataMode {
  return useMockData ? "demo" : "live";
}
