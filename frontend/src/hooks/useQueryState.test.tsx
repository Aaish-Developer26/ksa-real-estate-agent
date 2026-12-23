// @vitest-environment jsdom
import { act, cleanup, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, describe, expect, it } from "vitest";

import { boolParam, intParam, stringParam } from "../lib/queryParams";
import { useQueryState } from "./useQueryState";

const SCHEMA = { district: stringParam(), page: intParam(1, 1, 100), undervalued: boolParam() };

function wrapper(initialEntry: string) {
  return ({ children }: { children: ReactNode }) => (
    <MemoryRouter initialEntries={[initialEntry]}>{children}</MemoryRouter>
  );
}

function useStateWithLocation() {
  const [values, update] = useQueryState(SCHEMA);
  const { search } = useLocation();
  return { values, update, search };
}

afterEach(cleanup);

describe("useQueryState", () => {
  it("reads initial state from the URL (survives a reload)", () => {
    const { result } = renderHook(useStateWithLocation, { wrapper: wrapper("/explorer?district=Olaya&page=3") });
    expect(result.current.values).toEqual({ district: "Olaya", page: 3, undervalued: false });
  });

  it("writes several keys in one update and keeps the URL minimal", () => {
    const { result } = renderHook(useStateWithLocation, { wrapper: wrapper("/explorer?district=Olaya&page=3") });

    act(() => result.current.update({ undervalued: true, page: 1 }));

    expect(result.current.values).toEqual({ district: "Olaya", page: 1, undervalued: true });
    expect(result.current.search).toBe("?district=Olaya&undervalued=true");
  });

  it("removes a key when it is reset to its default", () => {
    const { result } = renderHook(useStateWithLocation, { wrapper: wrapper("/explorer?district=KAFD") });

    act(() => result.current.update({ district: "" }));

    expect(result.current.values.district).toBe("");
    expect(result.current.search).toBe("");
  });
});
