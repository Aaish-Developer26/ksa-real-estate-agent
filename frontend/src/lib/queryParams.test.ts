import { describe, expect, it } from "vitest";

import { applyParams, boolParam, enumParam, intParam, parseParams, stringParam } from "./queryParams";

const SCHEMA = {
  district: stringParam(),
  page: intParam(1, 1, 1000),
  undervalued: boolParam(),
  size: enumParam(["10", "25"], "10"),
};

describe("parseParams", () => {
  it("returns defaults for an empty URL", () => {
    expect(parseParams(SCHEMA, new URLSearchParams())).toEqual({
      district: "",
      page: 1,
      undervalued: false,
      size: "10",
    });
  });

  it("parses valid values", () => {
    const params = new URLSearchParams("district=Olaya&page=3&undervalued=true&size=25");
    expect(parseParams(SCHEMA, params)).toEqual({ district: "Olaya", page: 3, undervalued: true, size: "25" });
  });

  it("falls back to defaults for invalid values", () => {
    const params = new URLSearchParams("district=%20&page=0&undervalued=yes&size=99");
    expect(parseParams(SCHEMA, params)).toEqual({ district: "", page: 1, undervalued: false, size: "10" });
    expect(parseParams(SCHEMA, new URLSearchParams("page=2.5")).page).toBe(1);
    expect(parseParams(SCHEMA, new URLSearchParams("page=abc")).page).toBe(1);
  });
});

describe("applyParams", () => {
  it("sets changed values and drops values equal to the default", () => {
    const current = new URLSearchParams("district=Olaya&page=4");
    const next = applyParams(SCHEMA, current, { district: "", page: 2, undervalued: true });
    expect(next.toString()).toBe("page=2&undervalued=true");
  });

  it("keeps params outside the patch and the schema untouched", () => {
    const current = new URLSearchParams("district=KAFD&utm=x");
    const next = applyParams(SCHEMA, current, { page: 5 });
    expect(next.get("district")).toBe("KAFD");
    expect(next.get("utm")).toBe("x");
    expect(next.get("page")).toBe("5");
    expect(current.has("page")).toBe(false);
  });
});
