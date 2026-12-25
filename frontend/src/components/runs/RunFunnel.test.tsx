// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { parseFunnel } from "../../lib/runFunnel";
import { RunFunnel } from "./RunFunnel";

afterEach(cleanup);

describe("RunFunnel", () => {
  it("shows the new drop reasons and the suspect count", () => {
    const funnel = parseFunnel({
      found: 9, valid: 7, dropped: 2, flagged_outliers: 1,
      dropped_by_reason: { implausible_area: 1, implausible_price_per_sqm: 1 },
    });
    render(<RunFunnel funnel={funnel!} />);
    expect(screen.getByText("Suspect (kept)").nextSibling?.textContent).toBe("1");
    expect(screen.getByRole("list", { name: "Dropped by reason" }).textContent).toContain("Implausible price / m²");
  });

  it("hides the suspect stage when nothing was flagged", () => {
    render(<RunFunnel funnel={parseFunnel({ found: 2, valid: 2, dropped: 0, dropped_by_reason: {} })!} />);
    expect(screen.queryByText("Suspect (kept)")).toBeNull();
  });
});
