import { afterEach, describe, expect, it, vi } from "vitest";

import { API_BASE_URL, ApiError, apiFetch, buildUrl } from "./client";

function jsonResponse(body: unknown, status: number): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function mockFetch(impl: () => Promise<Response>) {
  const fetchMock = vi.fn<(input: string, init?: RequestInit) => Promise<Response>>(impl);
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

async function catchApiError(promise: Promise<unknown>): Promise<ApiError> {
  const error = await promise.then(
    () => null,
    (reason: unknown) => reason,
  );
  expect(error).toBeInstanceOf(ApiError);
  return error as ApiError;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("apiFetch error handling", () => {
  it("wraps network failures as ApiError with null status", async () => {
    mockFetch(() => Promise.reject(new TypeError("Failed to fetch")));

    const error = await catchApiError(apiFetch("/api/v1/analytics/kpis"));

    expect(error.status).toBeNull();
    expect(error.isNetworkError).toBe(true);
    expect(error.message).toBe("Cannot reach the API server");
  });

  it("uses FastAPI string detail for HTTP errors", async () => {
    mockFetch(() =>
      Promise.resolve(jsonResponse({ detail: "Analytics data store is unavailable" }, 503)),
    );

    const error = await catchApiError(apiFetch("/api/v1/analytics/kpis"));

    expect(error.status).toBe(503);
    expect(error.isNetworkError).toBe(false);
    expect(error.message).toBe("Analytics data store is unavailable");
  });

  it("joins FastAPI validation error messages", async () => {
    const detail = [
      { loc: ["query", "days"], msg: "Input should be less than or equal to 365", type: "x" },
      { loc: ["query", "bucket"], msg: "Input should be '1h', '6h', '1d' or '7d'", type: "y" },
    ];
    mockFetch(() => Promise.resolve(jsonResponse({ detail }, 422)));

    const error = await catchApiError(apiFetch("/api/v1/analytics/price-history"));

    expect(error.status).toBe(422);
    expect(error.message).toBe(
      "Input should be less than or equal to 365; Input should be '1h', '6h', '1d' or '7d'",
    );
  });

  it("falls back to a generic message for non-JSON error bodies", async () => {
    mockFetch(() => Promise.resolve(new Response("<html>Bad Gateway</html>", { status: 502 })));

    const error = await catchApiError(apiFetch("/health"));

    expect(error.status).toBe(502);
    expect(error.message).toBe("Request failed with status 502");
  });

  it("re-throws aborts untouched so React Query can cancel queries", async () => {
    mockFetch(() => Promise.reject(new DOMException("Aborted", "AbortError")));

    await expect(apiFetch("/health")).rejects.toMatchObject({ name: "AbortError" });
  });

  it("returns parsed JSON and drops undefined query params on success", async () => {
    const fetchMock = mockFetch(() => Promise.resolve(jsonResponse({ districts: [] }, 200)));

    const data = await apiFetch("/api/v1/analytics/listings", {
      params: { district: "Olaya", limit: 20, property_type: undefined },
    });

    expect(data).toEqual({ districts: [] });
    expect(fetchMock.mock.calls[0]?.[0]).toBe(
      `${API_BASE_URL}/api/v1/analytics/listings?district=Olaya&limit=20`,
    );
  });
});

describe("apiFetch POST", () => {
  it("sends a JSON body with POST and content-type", async () => {
    const fetchMock = mockFetch(() => Promise.resolve(jsonResponse({ run_id: "r1" }, 202)));

    await apiFetch("/api/v1/runs", { body: { districts: ["Olaya"] } });

    const init = fetchMock.mock.calls[0]?.[1];
    expect(init?.method).toBe("POST");
    expect(init?.body).toBe(JSON.stringify({ districts: ["Olaya"] }));
    expect(new Headers(init?.headers).get("Content-Type")).toBe("application/json");
  });
});

describe("buildUrl", () => {
  it("serialises booleans and numbers", () => {
    expect(buildUrl("/x", { undervalued_only: true, offset: 0 })).toBe(
      `${API_BASE_URL}/x?undervalued_only=true&offset=0`,
    );
  });
});
