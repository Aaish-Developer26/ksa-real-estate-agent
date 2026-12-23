import { describe, expect, it } from "vitest";

import { parseParams } from "./queryParams";
import { DATA_MODE_SCHEMA, modeOfRun, withDataMode } from "./dataMode";

describe("data mode URL state", () => {
  it("defaults to live and ignores unknown values", () => {
    expect(parseParams(DATA_MODE_SCHEMA, new URLSearchParams("")).mode).toBe("live");
    expect(parseParams(DATA_MODE_SCHEMA, new URLSearchParams("mode=demo")).mode).toBe("demo");
    expect(parseParams(DATA_MODE_SCHEMA, new URLSearchParams("mode=mock")).mode).toBe("live");
  });
});

describe("withDataMode", () => {
  it("adds non-default modes and keeps existing query params", () => {
    expect(withDataMode("/explorer", "demo")).toBe("/explorer?mode=demo");
    expect(withDataMode("/explorer?undervalued=true", "all")).toBe("/explorer?undervalued=true&mode=all");
  });

  it("leaves live (the default) out of the URL", () => {
    expect(withDataMode("/trends", "live")).toBe("/trends");
    expect(withDataMode("/explorer?mode=demo&page=2", "live")).toBe("/explorer?page=2");
  });

  it("maps a run's data source to the analytics mode that shows it", () => {
    expect(modeOfRun(true)).toBe("demo");
    expect(modeOfRun(false)).toBe("live");
  });
});
