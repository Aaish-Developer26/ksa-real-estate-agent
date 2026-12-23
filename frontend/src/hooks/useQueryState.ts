import { useCallback, useMemo } from "react";
import { useSearchParams } from "react-router-dom";

import { type ParamSchema, type ParamValues, applyParams, parseParams } from "../lib/queryParams";

/**
 * Filter state stored in the URL, so a refresh or shared link keeps it.
 * `schema` must be a stable (module-level) object. Updates replace the
 * history entry rather than pushing one per keystroke or slider step.
 */
export function useQueryState<S extends ParamSchema>(schema: S) {
  const [searchParams, setSearchParams] = useSearchParams();
  const values = useMemo(() => parseParams(schema, searchParams), [schema, searchParams]);
  const update = useCallback(
    (patch: Partial<ParamValues<S>>) =>
      setSearchParams((current) => applyParams(schema, current, patch), { replace: true }),
    [schema, setSearchParams],
  );
  return [values, update] as const;
}
