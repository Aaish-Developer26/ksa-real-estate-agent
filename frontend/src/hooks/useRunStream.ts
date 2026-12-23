import { useEffect, useState } from "react";

import { fetchRunEvents, runStreamUrl } from "../api/hooks";
import type { RunEvent, RunEventsResponse } from "../api/types";
import { mergeEvents } from "../lib/runTimeline";

/** The subset of the browser EventSource this hook uses (injectable for tests). */
export interface EventSourceLike {
  readonly readyState: number;
  onopen: ((event: Event) => void) | null;
  onerror: ((event: Event) => void) | null;
  addEventListener(type: string, listener: (event: MessageEvent<string>) => void): void;
  close(): void;
}

export type StreamTransport = "idle" | "connecting" | "sse" | "polling" | "closed";

export interface RunStreamOptions {
  createEventSource?: ((url: string) => EventSourceLike) | null;
  fetchEvents?: (runId: string, afterSeq: number, signal: AbortSignal) => Promise<RunEventsResponse>;
  pollIntervalMs?: number;
  /** Consecutive SSE errors without any message before falling back to polling. */
  maxSseErrors?: number;
}

export interface RunStreamState {
  events: RunEvent[];
  finished: boolean;
  transport: StreamTransport;
  error: Error | null;
}

const CLOSED = 2;
const IDLE: RunStreamState = { events: [], finished: false, transport: "idle", error: null };

// Module-level so the effect's dependencies stay stable across renders.
const BROWSER_EVENT_SOURCE: ((url: string) => EventSourceLike) | null =
  typeof EventSource === "undefined" ? null : (url) => new EventSource(url);

function parseEvent(raw: string): RunEvent | null {
  try {
    const value: unknown = JSON.parse(raw);
    return typeof value === "object" && value !== null && "seq" in value ? (value as RunEvent) : null;
  } catch {
    return null;
  }
}

/**
 * Follows a run's progress: Server-Sent Events first (the browser reconnects
 * with Last-Event-ID), falling back to polling /events every 2 s when SSE is
 * unsupported or keeps failing. Everything is torn down on unmount or run change.
 */
export function useRunStream(runId: string, options: RunStreamOptions = {}): RunStreamState {
  const {
    createEventSource = BROWSER_EVENT_SOURCE,
    fetchEvents = fetchRunEvents,
    pollIntervalMs = 2_000,
    maxSseErrors = 3,
  } = options;
  const [state, setState] = useState<RunStreamState>(IDLE);

  useEffect(() => {
    setState(runId ? { ...IDLE, transport: "connecting" } : IDLE);
    if (!runId) return undefined;

    let disposed = false;
    let lastSeq = 0;
    let source: EventSourceLike | null = null;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const controller = new AbortController();

    const receive = (incoming: readonly RunEvent[]) => {
      if (incoming.length === 0) return;
      lastSeq = Math.max(lastSeq, ...incoming.map((event) => event.seq));
      setState((current) => ({ ...current, events: mergeEvents(current.events, incoming), error: null }));
    };
    const finish = () => {
      source?.close();
      clearTimeout(timer);
      setState((current) => ({ ...current, finished: true, transport: "closed" }));
    };

    const poll = async () => {
      try {
        const page = await fetchEvents(runId, lastSeq, controller.signal);
        if (disposed) return;
        receive(page.events);
        if (page.finished) return finish();
      } catch (cause) {
        if (disposed) return;
        setState((current) => ({ ...current, error: cause instanceof Error ? cause : new Error(String(cause)) }));
      }
      timer = setTimeout(() => void poll(), pollIntervalMs);
    };
    const startPolling = () => {
      setState((current) => ({ ...current, transport: "polling" }));
      void poll();
    };

    if (createEventSource === null) {
      startPolling();
    } else {
      let errors = 0;
      source = createEventSource(runStreamUrl(runId, lastSeq));
      source.onopen = () => setState((current) => ({ ...current, transport: "sse" }));
      source.addEventListener("run_event", (message) => {
        errors = 0;
        const event = parseEvent(message.data);
        if (event) receive([event]);
      });
      source.addEventListener("end", finish);
      source.onerror = () => {
        errors += 1;
        // The browser retries on its own (sending Last-Event-ID); give up only if it can't.
        if (source && (source.readyState === CLOSED || errors >= maxSseErrors)) {
          source.close();
          source = null;
          startPolling();
        }
      };
    }

    return () => {
      disposed = true;
      source?.close();
      clearTimeout(timer);
      controller.abort();
    };
  }, [runId, createEventSource, fetchEvents, pollIntervalMs, maxSseErrors]);

  return state;
}
