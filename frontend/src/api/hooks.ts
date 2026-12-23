import { type UseQueryResult, keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch, buildUrl } from "./client";
import type {
  GroupedPriceHistoryParams,
  GroupedPriceHistoryResponse,
  HealthResponse,
  HeatmapResponse,
  KPIResponse,
  ListingDetail,
  DataMode,
  ListingsPage,
  ListingsParams,
  MetaResponse,
  PriceHistoryParams,
  PriceHistoryResponse,
  RunConfigResponse,
  RunCreateRequest,
  RunCreatedResponse,
  RunDetail,
  RunEventsResponse,
  RunListResponse,
  RunStatus,
} from "./types";

const ANALYTICS = "/api/v1/analytics";
const RUNS = "/api/v1/runs";
const ACTIVE_RUN_POLL_MS = 5_000;

const ACTIVE_STATUSES: readonly RunStatus[] = ["queued", "running"];

export function isActiveRun(status: RunStatus | undefined): boolean {
  return status !== undefined && ACTIVE_STATUSES.includes(status);
}
const HEALTH_POLL_MS = 15_000;

export function useHealth() {
  return useQuery({
    queryKey: ["health"],
    queryFn: ({ signal }) => apiFetch<HealthResponse>("/health", { signal }),
    refetchInterval: HEALTH_POLL_MS,
    retry: false,
  });
}

export function useKpis(mode: DataMode) {
  return useQuery({
    queryKey: ["analytics", "kpis", mode],
    queryFn: ({ signal }) => apiFetch<KPIResponse>(`${ANALYTICS}/kpis`, { params: { data_mode: mode }, signal }),
  });
}

export function useHeatmap(mode: DataMode) {
  return useQuery({
    queryKey: ["analytics", "heatmap", mode],
    queryFn: ({ signal }) =>
      apiFetch<HeatmapResponse>(`${ANALYTICS}/heatmap`, { params: { data_mode: mode }, signal }),
  });
}

interface QueryToggle {
  enabled?: boolean;
}

export function usePriceHistory(
  params: PriceHistoryParams,
  options?: QueryToggle,
): UseQueryResult<PriceHistoryResponse>;
export function usePriceHistory(
  params: GroupedPriceHistoryParams,
  options?: QueryToggle,
): UseQueryResult<GroupedPriceHistoryResponse>;
/** One series, or one series per district (single request) when `group_by: "district"`. */
export function usePriceHistory(
  params: PriceHistoryParams | GroupedPriceHistoryParams,
  options: QueryToggle = {},
): UseQueryResult<PriceHistoryResponse | GroupedPriceHistoryResponse> {
  return useQuery({
    queryKey: ["analytics", "price-history", params],
    queryFn: ({ signal }) =>
      apiFetch<PriceHistoryResponse | GroupedPriceHistoryResponse>(`${ANALYTICS}/price-history`, {
        params: { ...params },
        signal,
      }),
    enabled: options.enabled ?? true,
  });
}

export function useListings(params: ListingsParams) {
  return useQuery({
    queryKey: ["analytics", "listings", params],
    queryFn: ({ signal }) =>
      apiFetch<ListingsPage>(`${ANALYTICS}/listings`, { params: { ...params }, signal }),
    placeholderData: keepPreviousData,
  });
}

export function useListing(listingId: string, mode: DataMode) {
  return useQuery({
    queryKey: ["analytics", "listing", listingId, mode],
    queryFn: ({ signal }) =>
      apiFetch<ListingDetail>(`${ANALYTICS}/listings/${encodeURIComponent(listingId)}`, {
        params: { data_mode: mode },
        signal,
      }),
    enabled: listingId !== "",
  });
}

export function useMeta(mode: DataMode) {
  return useQuery({
    queryKey: ["analytics", "meta", mode],
    queryFn: ({ signal }) => apiFetch<MetaResponse>(`${ANALYTICS}/meta`, { params: { data_mode: mode }, signal }),
    staleTime: 5 * 60_000,
  });
}

export function useRunConfig() {
  return useQuery({
    queryKey: ["runs", "config"],
    queryFn: ({ signal }) => apiFetch<RunConfigResponse>(`${RUNS}/config`, { signal }),
    staleTime: 5 * 60_000,
  });
}

/** Recent runs; refreshes every 5 s while any listed run is still active. */
export function useRuns(limit = 20) {
  return useQuery({
    queryKey: ["runs", "list", limit],
    queryFn: ({ signal }) => apiFetch<RunListResponse>(RUNS, { params: { limit }, signal }),
    refetchInterval: (query) =>
      query.state.data?.runs.some((run) => isActiveRun(run.status)) ? ACTIVE_RUN_POLL_MS : false,
  });
}

export function useRun(runId: string) {
  return useQuery({
    queryKey: ["runs", "detail", runId],
    queryFn: ({ signal }) => apiFetch<RunDetail>(`${RUNS}/${encodeURIComponent(runId)}`, { signal }),
    enabled: runId !== "",
  });
}

export function useStartRun() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (request: RunCreateRequest) => apiFetch<RunCreatedResponse>(RUNS, { body: request }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["runs", "list"] }),
  });
}

/** One page of run events after `afterSeq` (polling fallback for the SSE stream). */
export function fetchRunEvents(runId: string, afterSeq: number, signal?: AbortSignal): Promise<RunEventsResponse> {
  return apiFetch<RunEventsResponse>(`${RUNS}/${encodeURIComponent(runId)}/events`, {
    params: { after_seq: afterSeq },
    ...(signal ? { signal } : {}),
  });
}

export function runStreamUrl(runId: string, afterSeq: number): string {
  return buildUrl(`${RUNS}/${encodeURIComponent(runId)}/stream`, { after_seq: afterSeq });
}
