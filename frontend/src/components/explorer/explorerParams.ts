import type { DataMode, ListingsParams } from "../../api/types";
import { type ParamValues, boolParam, enumParam, intParam, stringParam } from "../../lib/queryParams";

export const PAGE_SIZES = ["10", "25"] as const;
export const MAX_MIN_DISCOUNT = 50;
/** Backend caps offset at 10,000 (src/api/routes/analytics.py MAX_OFFSET). */
const MAX_OFFSET = 10_000;

export const EXPLORER_SCHEMA = {
  district: stringParam(),
  type: stringParam(),
  undervalued: boolParam(),
  minDiscount: intParam(0, 0, MAX_MIN_DISCOUNT),
  size: enumParam(PAGE_SIZES, "10"),
  page: intParam(1, 1, MAX_OFFSET + 1),
  /** Listing shown in the details drawer; "" means closed. Kept in the URL so links are shareable. */
  listing: stringParam(),
};

export type ExplorerState = ParamValues<typeof EXPLORER_SCHEMA>;

export const FILTER_DEFAULTS: Pick<ExplorerState, "district" | "type" | "undervalued" | "minDiscount" | "page"> = {
  district: "",
  type: "",
  undervalued: false,
  minDiscount: 0,
  page: 1,
};

export function hasActiveFilters(state: ExplorerState): boolean {
  return state.district !== "" || state.type !== "" || state.undervalued || state.minDiscount > 0;
}

/** Maps URL state to API params; the page is clamped so the offset never exceeds the backend cap. */
export function toListingsParams(
  state: ExplorerState,
  mode: DataMode,
): ListingsParams & { limit: number; offset: number } {
  const limit = Number(state.size);
  const page = Math.min(state.page, Math.floor(MAX_OFFSET / limit) + 1);
  return {
    data_mode: mode,
    limit,
    offset: (page - 1) * limit,
    ...(state.district ? { district: state.district } : {}),
    ...(state.type ? { property_type: state.type } : {}),
    ...(state.undervalued ? { undervalued_only: true } : {}),
    ...(state.minDiscount > 0 ? { min_discount_pct: state.minDiscount } : {}),
  };
}
