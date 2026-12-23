export const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL ?? "http://127.0.0.1:8000"
).replace(/\/+$/, "");

export type QueryValue = string | number | boolean | undefined;

/** Error raised for any failed API call. `status` is null when the server was unreachable. */
export class ApiError extends Error {
  readonly status: number | null;
  readonly url: string;

  constructor(message: string, status: number | null, url: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.url = url;
  }

  get isNetworkError(): boolean {
    return this.status === null;
  }
}

export function buildUrl(path: string, params?: Readonly<Record<string, QueryValue>>): string {
  // Relative resolution keeps any path prefix on the base URL (e.g. /backend).
  const url = new URL(path.replace(/^\/+/, ""), `${API_BASE_URL}/`);
  for (const [key, value] of Object.entries(params ?? {})) {
    if (value !== undefined && value !== "") url.searchParams.set(key, String(value));
  }
  return url.toString();
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

/** Extracts FastAPI's `detail` (string, or list of validation errors) into one message. */
function detailMessage(body: unknown): string | null {
  if (!isRecord(body)) return null;
  const { detail } = body;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    const messages = detail
      .map((item) => (isRecord(item) && typeof item.msg === "string" ? item.msg : null))
      .filter((msg): msg is string => msg !== null);
    return messages.length > 0 ? messages.join("; ") : null;
  }
  return null;
}

async function readErrorMessage(response: Response): Promise<string> {
  const fallback = `Request failed with status ${response.status}`;
  try {
    const body: unknown = await response.json();
    return detailMessage(body) ?? fallback;
  } catch {
    return fallback;
  }
}

export interface ApiFetchOptions {
  params?: Readonly<Record<string, QueryValue>>;
  signal?: AbortSignal;
  method?: "GET" | "POST";
  /** Serialised as JSON. */
  body?: unknown;
}

function requestInit(options: ApiFetchOptions): RequestInit {
  const hasBody = options.body !== undefined;
  return {
    method: options.method ?? (hasBody ? "POST" : "GET"),
    headers: { Accept: "application/json", ...(hasBody ? { "Content-Type": "application/json" } : {}) },
    ...(hasBody ? { body: JSON.stringify(options.body) } : {}),
    ...(options.signal ? { signal: options.signal } : {}),
  };
}

/** Fetches JSON from the backend, throwing ApiError on network or HTTP failure. */
export async function apiFetch<T>(path: string, options: ApiFetchOptions = {}): Promise<T> {
  const url = buildUrl(path, options.params);
  let response: Response;
  try {
    response = await fetch(url, requestInit(options));
  } catch (cause) {
    if (cause instanceof DOMException && cause.name === "AbortError") throw cause;
    throw new ApiError("Cannot reach the API server", null, url);
  }
  if (!response.ok) {
    throw new ApiError(await readErrorMessage(response), response.status, url);
  }
  return (await response.json()) as T;
}
