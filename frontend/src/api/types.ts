/**
 * Mirrors backend Pydantic models in src/api/schemas/analytics.py and
 * HealthResponse in src/api/schemas/__init__.py. Field names match exactly.
 * Datetimes arrive as ISO 8601 strings; SAR values are raw (unconverted).
 */

export type PriceBucket = "1h" | "6h" | "1d" | "7d";

export type PriceHistoryGroupBy = "district";

/** Analytics data_mode query param: live (default) | demo (mock runs + seeded history) | all. */
export type DataMode = "live" | "demo" | "all";

export type Severity = "low" | "medium" | "high" | "critical";

export interface KPIResponse {
  total_listings: number;
  districts_covered: number;
  median_price_per_sqm: number | null;
  undervalued_count: number;
  undervalued_threshold_pct: number;
  high_risk_flag_count: number;
  last_run_at: string | null;
  currency: "SAR";
}

export interface HeatmapCell {
  district: string;
  property_type: string;
  median_price_per_sqm: number;
  listing_count: number;
}

export interface HeatmapResponse {
  cells: HeatmapCell[];
  districts: string[];
  property_types: string[];
}

export interface PriceHistoryPoint {
  bucket: string;
  median_price_per_sqm: number;
  sample_count: number;
}

export interface PriceHistoryResponse {
  district: string | null;
  days: number;
  bucket: PriceBucket;
  points: PriceHistoryPoint[];
}

export interface DistrictPriceSeries {
  district: string;
  points: PriceHistoryPoint[];
}

export interface GroupedPriceHistoryResponse {
  district: string | null;
  days: number;
  bucket: PriceBucket;
  group_by: PriceHistoryGroupBy;
  series: DistrictPriceSeries[];
}

export interface ComplianceFlagSummary {
  flag_type: string;
  severity: Severity;
  description: string | null;
}

export interface AnalyticsListing {
  listing_id: string;
  run_id: string | null;
  title_en: string | null;
  source_url: string | null;
  price_sar: number | null;
  area_sqm: number | null;
  price_per_sqm: number;
  district: string;
  property_type: string;
  is_waqf: boolean;
  /** Advertisement licence number as shown in the listing text — not verified (check it with REGA). */
  ad_licence_number: string | null;
  /** District benchmark: median price/m² of its non-outlier listings; null when the district has too few. */
  district_median_price_per_sqm: number | null;
  /** How many listings the benchmark median uses. */
  benchmark_listing_count: number | null;
  /** Positive = below the median; null without a benchmark. */
  discount_vs_district_median_pct: number | null;
  /** At least UNDERVALUED_DISCOUNT below the district median and not a flagged outlier (decided in code). */
  is_undervalued: boolean;
  /** Price/m² is a robust outlier within its district: suspect — verify (never an opportunity). */
  is_price_outlier: boolean;
  outlier_reason: string | null;
  normalized_at: string | null;
  compliance_flags: ComplianceFlagSummary[];
}

export interface ComplianceFlagDetail extends ComplianceFlagSummary {
  id: number;
  flagged_at: string | null;
}

export interface ListingDetail extends AnalyticsListing {
  compliance_flags: ComplianceFlagDetail[];
}

export interface ListingsPage {
  total: number;
  limit: number;
  offset: number;
  items: AnalyticsListing[];
}

export interface DistrictOption {
  district: string;
  listing_count: number;
}

export interface PropertyTypeOption {
  property_type: string;
  listing_count: number;
}

export interface MetaResponse {
  districts: DistrictOption[];
  property_types: PropertyTypeOption[];
  /** UNDERVALUED_DISCOUNT setting: discount vs district median that counts as undervalued. */
  undervalued_threshold_pct: number;
}

export interface HealthResponse {
  status: "healthy" | "degraded" | "unhealthy";
  database: string;
  redis: string;
  version: string;
}

/** Query params for GET /api/v1/analytics/price-history. */
export interface PriceHistoryParams {
  data_mode: DataMode;
  district?: string;
  days?: number;
  bucket?: PriceBucket;
}

/** Query params for GET /api/v1/analytics/price-history?group_by=district. */
export interface GroupedPriceHistoryParams extends PriceHistoryParams {
  group_by: PriceHistoryGroupBy;
}

/** Query params for GET /api/v1/analytics/listings. */
export interface ListingsParams {
  data_mode: DataMode;
  district?: string;
  property_type?: string;
  undervalued_only?: boolean;
  min_discount_pct?: number;
  limit?: number;
  offset?: number;
}

// ── Pipeline runs (src/api/schemas/runs.py) ───────────────────

export type RunStatus = "queued" | "running" | "completed" | "completed_no_data" | "failed";

export type DropReason =
  | "non_listing_url"
  | "missing_price"
  | "missing_area"
  | "implausible_area"
  | "implausible_price_per_sqm"
  | "unknown_district"
  | "out_of_scope"
  | "failed_validation";

/** Cleaning funnel for one run: found → valid, with dropped counts by reason. */
export interface DataFunnel {
  found: number;
  valid: number;
  dropped: number;
  dropped_by_reason: Record<DropReason, number>;
  /** Valid listings flagged as price/m² outliers (kept, shown as "suspect — verify"). */
  flagged_outliers: number;
}
/** One search query the sourcing agent sent (live runs). */
export interface SourcingQuery {
  district: string;
  query: string;
  results: number;
  /** Results whose URL is a single listing. */
  single_listings: number;
  /** Listings kept from this query. */
  kept: number;
  /** Error message when the search call failed. */
  error: string | null;
}

/** Yield of one portal across a run's searches. */
export interface SourcingPortalStats {
  results: number;
  single_listings: number;
  with_price: number;
  with_area: number;
  with_both: number;
  kept: number;
}

export type SourcingOutcome = "ok" | "no_results" | "no_usable_listings" | "failed";

/** What sourcing did, carried by the sourcing step's event payload (`sourcing`). */
export interface SourcingReport {
  mode: PipelineMode;
  queries: SourcingQuery[];
  query_budget: number;
  queries_used: number;
  /** Portal name (bayut, propertyfinder, aqar, wasalt, other) → yield. */
  portals: Record<string, SourcingPortalStats>;
  /** Results not kept, by reason (not_single_listing, missing_price, …). */
  dropped: Record<string, number>;
  search_errors: number;
  first_error: string | null;
  results_total: number;
  items_parsed: number;
  items_kept: number;
  llm_calls: number;
  outcome: SourcingOutcome;
  /** Plain-language reason when the result is empty or failed. */
  reason: string | null;
}

export type RunEventStatus = "started" | "completed" | "failed";
export type PipelineMode = "demo" | "live";
export interface RunCreateRequest {
  districts: string[];
  max_listings_per_district: number;
  /** true = Demo (mock listings, still calls the LLM), false = Live (Brave Search + LLM). */
  use_mock_data: boolean;
}

export interface RunCreatedResponse {
  run_id: string;
  status: "queued";
  stream_url: string;
  events_url: string;
}

export interface RunParams {
  districts?: string[];
  max_listings_per_district?: number;
  use_mock_data?: boolean | null;
}

export interface RunSummary {
  run_id: string;
  status: RunStatus;
  use_mock_data: boolean;
  created_at: string | null;
  started_at: string | null;
  completed_at: string | null;
  duration_seconds: number | null;
  total_listings: number;
  params: RunParams;
  /** Seconds per pipeline step (graph node), recorded when the run finished. */
  step_durations?: Record<string, number> | null;
}

export interface RunListResponse {
  runs: RunSummary[];
}

export interface RunDetail extends RunSummary {
  report: string | null;
  data_funnel: DataFunnel | null;
}

/** Key counts carried by node events (raw, cleaned, undervalued, flags, errors), run metadata and the data funnel. */
export type RunEventPayload = Readonly<Record<string, unknown>>;

export interface RunEvent {
  seq: number;
  /** Graph node (sourcing_agent, cleaning_agent, …) or "run". */
  node: string;
  status: RunEventStatus;
  message: string | null;
  payload: RunEventPayload;
  created_at: string;
}

export interface RunEventsResponse {
  run_id: string;
  status: RunStatus;
  finished: boolean;
  events: RunEvent[];
}

export interface RunConfigResponse {
  max_districts: number;
  max_listings_per_district: number;
}
