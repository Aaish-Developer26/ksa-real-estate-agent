import { describe, expect, it } from "vitest";

import { HEATMAP_SUBTITLE, noUndervaluedText, undervaluedRuleLabel } from "./valuation";

describe("undervalued threshold labels (from /meta)", () => {
  it.each([
    [20, "≥ 20% below median"],
    [25, "≥ 25% below median"],
    [17.5, "≥ 17.5% below median"],
    [undefined, "Below the district median"],
  ] as const)("%s → %s", (pct, label) => {
    expect(undervaluedRuleLabel(pct)).toBe(label);
  });

  it("uses the setting in the empty state", () => {
    expect(noUndervaluedText(30)).toBe("No listing is currently at least 30% below its district median price per m².");
  });

  it("says the heatmap keeps outliers", () => {
    expect(HEATMAP_SUBTITLE).toMatch(/all valid listings, outliers included/);
  });
});
