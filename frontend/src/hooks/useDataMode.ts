import { useCallback } from "react";

import type { DataMode } from "../api/types";
import { DATA_MODE_SCHEMA } from "../lib/dataMode";
import { useQueryState } from "./useQueryState";

/** Live / Demo / All analytics data mode, stored in the URL as `?mode=`. */
export function useDataMode(): [DataMode, (mode: DataMode) => void] {
  const [{ mode }, update] = useQueryState(DATA_MODE_SCHEMA);
  const setMode = useCallback((next: DataMode) => update({ mode: next }), [update]);
  return [mode, setMode];
}
