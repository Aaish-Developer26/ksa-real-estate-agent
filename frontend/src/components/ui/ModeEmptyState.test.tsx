// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it } from "vitest";

import { ModeEmptyState } from "./ModeEmptyState";

afterEach(cleanup);

describe("ModeEmptyState", () => {
  it("tells Live users to start a Live run, linking to the Run page", () => {
    render(
      <MemoryRouter>
        <ModeEmptyState mode="live" fallback={<p>fallback</p>} />
      </MemoryRouter>,
    );
    expect(screen.getByText("No live data yet")).toBeTruthy();
    expect(screen.getByText("Start a Live run.")).toBeTruthy();
    expect(screen.getByRole("link").getAttribute("href")).toBe("/run");
    expect(screen.queryByText("fallback")).toBeNull();
  });

  it.each(["demo", "all"] as const)("shows the regular empty state in %s mode", (mode) => {
    render(
      <MemoryRouter>
        <ModeEmptyState mode={mode} fallback={<p>fallback</p>} />
      </MemoryRouter>,
    );
    expect(screen.getByText("fallback")).toBeTruthy();
    expect(screen.queryByText("No live data yet")).toBeNull();
  });
});
