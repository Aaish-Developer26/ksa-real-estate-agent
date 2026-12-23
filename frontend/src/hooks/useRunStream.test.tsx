// @vitest-environment jsdom
import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { RunEvent, RunEventsResponse } from "../api/types";
import { type EventSourceLike, type RunStreamOptions, useRunStream } from "./useRunStream";

function event(seq: number, node = "run", status: RunEvent["status"] = "started"): RunEvent {
  return { seq, node, status, message: null, payload: {}, created_at: "2026-11-04T09:00:00Z" };
}

class FakeEventSource implements EventSourceLike {
  static instances: FakeEventSource[] = [];
  readyState = 0;
  onopen: ((event: Event) => void) | null = null;
  onerror: ((event: Event) => void) | null = null;
  closed = false;
  private listeners = new Map<string, ((event: MessageEvent<string>) => void)[]>();

  readonly url: string;

  constructor(url: string) {
    this.url = url;
    FakeEventSource.instances.push(this);
  }

  addEventListener(type: string, listener: (event: MessageEvent<string>) => void): void {
    this.listeners.set(type, [...(this.listeners.get(type) ?? []), listener]);
  }

  close(): void {
    this.closed = true;
    this.readyState = 2;
  }

  open(): void {
    this.readyState = 1;
    this.onopen?.(new Event("open"));
  }

  emit(type: string, data: unknown): void {
    const message = new MessageEvent<string>(type, { data: JSON.stringify(data) });
    for (const listener of this.listeners.get(type) ?? []) listener(message);
  }

  fail(readyState: number): void {
    this.readyState = readyState;
    this.onerror?.(new Event("error"));
  }
}

const createEventSource = (url: string) => new FakeEventSource(url);
const latest = () => FakeEventSource.instances[FakeEventSource.instances.length - 1]!;

function page(events: RunEvent[], finished: boolean): RunEventsResponse {
  return { run_id: "run-1", status: finished ? "completed" : "running", finished, events };
}

beforeEach(() => {
  FakeEventSource.instances = [];
  vi.useFakeTimers();
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("useRunStream over SSE", () => {
  it("collects events in seq order without duplicates and closes on end", () => {
    const fetchEvents = vi.fn<NonNullable<RunStreamOptions["fetchEvents"]>>();
    const { result } = renderHook(() => useRunStream("run-1", { createEventSource, fetchEvents }));

    const source = latest();
    expect(source.url).toContain("/api/v1/runs/run-1/stream?after_seq=0");
    act(() => {
      source.open();
      source.emit("run_event", event(2, "sourcing_agent"));
      source.emit("run_event", event(1));
      source.emit("run_event", event(2, "sourcing_agent"));
    });
    expect(result.current.transport).toBe("sse");
    expect(result.current.events.map((e) => e.seq)).toEqual([1, 2]);

    act(() => source.emit("end", { status: "completed" }));
    expect(result.current.finished).toBe(true);
    expect(result.current.transport).toBe("closed");
    expect(source.closed).toBe(true);
    expect(fetchEvents).not.toHaveBeenCalled();
  });

  it("lets the browser reconnect on transient errors (no fallback yet)", () => {
    const fetchEvents = vi.fn<NonNullable<RunStreamOptions["fetchEvents"]>>();
    renderHook(() => useRunStream("run-1", { createEventSource, fetchEvents, maxSseErrors: 3 }));
    act(() => latest().fail(0)); // CONNECTING: EventSource retries itself with Last-Event-ID
    expect(latest().closed).toBe(false);
    expect(fetchEvents).not.toHaveBeenCalled();
  });
});

describe("useRunStream polling fallback", () => {
  it("falls back to polling from the last seq when the stream closes, until finished", async () => {
    const fetchEvents = vi
      .fn<NonNullable<RunStreamOptions["fetchEvents"]>>()
      .mockResolvedValueOnce(page([event(2)], false))
      .mockResolvedValueOnce(page([event(3, "run", "completed")], true));
    const { result } = renderHook(() => useRunStream("run-1", { createEventSource, fetchEvents, pollIntervalMs: 2000 }));

    act(() => {
      latest().open();
      latest().emit("run_event", event(1));
      latest().fail(2); // CLOSED: e.g. proxy strips text/event-stream
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(result.current.transport).toBe("polling");
    expect(fetchEvents).toHaveBeenLastCalledWith("run-1", 1, expect.any(AbortSignal));

    await act(async () => {
      await vi.advanceTimersByTimeAsync(2000);
    });
    expect(fetchEvents).toHaveBeenLastCalledWith("run-1", 2, expect.any(AbortSignal));
    expect(result.current.events.map((e) => e.seq)).toEqual([1, 2, 3]);
    expect(result.current.finished).toBe(true);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(10_000);
    });
    expect(fetchEvents).toHaveBeenCalledTimes(2);
  });

  it("polls directly when EventSource is unsupported and keeps polling after errors", async () => {
    const fetchEvents = vi
      .fn<NonNullable<RunStreamOptions["fetchEvents"]>>()
      .mockRejectedValueOnce(new Error("network down"))
      .mockResolvedValue(page([event(1)], false));
    const { result } = renderHook(() => useRunStream("run-1", { createEventSource: null, fetchEvents }));

    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(result.current.transport).toBe("polling");
    expect(result.current.error?.message).toBe("network down");

    await act(async () => {
      await vi.advanceTimersByTimeAsync(2000);
    });
    expect(result.current.error).toBeNull();
    expect(result.current.events).toHaveLength(1);
  });
});

describe("useRunStream cleanup", () => {
  it("closes the stream and stops polling on unmount", async () => {
    const fetchEvents = vi.fn<NonNullable<RunStreamOptions["fetchEvents"]>>().mockResolvedValue(page([], false));
    const { unmount } = renderHook(() => useRunStream("run-1", { createEventSource, fetchEvents, maxSseErrors: 1 }));
    act(() => latest().fail(0));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    const callsBeforeUnmount = fetchEvents.mock.calls.length;

    unmount();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10_000);
    });
    expect(fetchEvents).toHaveBeenCalledTimes(callsBeforeUnmount);
    expect(fetchEvents.mock.calls[0]?.[2].aborted).toBe(true);
  });

  it("closes the old stream and starts fresh when the run changes", () => {
    const { rerender, result } = renderHook(({ id }) => useRunStream(id, { createEventSource }), {
      initialProps: { id: "run-1" },
    });
    const first = latest();
    act(() => first.emit("run_event", event(1)));
    rerender({ id: "run-2" });
    expect(first.closed).toBe(true);
    expect(latest().url).toContain("/runs/run-2/stream");
    expect(result.current.events).toEqual([]);
  });

  it("stays idle without a run id", () => {
    const { result } = renderHook(() => useRunStream("", { createEventSource }));
    expect(result.current.transport).toBe("idle");
    expect(FakeEventSource.instances).toHaveLength(0);
  });
});
