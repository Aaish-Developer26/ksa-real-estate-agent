// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import type { ComplianceFlagSummary, Severity } from "../../api/types";
import type { AnalyticsListing } from "../../api/types";
import { discountBadge, highestRisk, listingFlagBadges, outlierBadge, riskBadge, severityBadge } from "../../lib/listingBadges";
import { DiscountBadge, FlagBadges, OutlierBadge, RiskBadge } from "./ListingBadges";

function flag(severity: Severity): ComplianceFlagSummary {
  return { flag_type: "test", severity, description: null };
}

afterEach(cleanup);

describe("discount badge mapping", () => {
  it.each([
    [23.4, "-23%", "primary"],
    [20, "-20%", "primary"],
    [0.4, "0%", "neutral"],
    [-5.2, "+5%", "neutral"],
  ] as const)("%d%% → %s (%s)", (pct, label, tone) => {
    expect(discountBadge(pct)).toEqual({ label, tone });
  });

  it("renders the label with the teal primary token", () => {
    render(<DiscountBadge discountPct={23.4} />);
    const badge = screen.getByText("-23%");
    expect(badge.className).toContain("text-primary-light");
  });
});

describe("risk badge mapping", () => {
  it("picks the highest severity across flags", () => {
    expect(highestRisk([])).toBe("none");
    expect(highestRisk([flag("low"), flag("medium")])).toBe("medium");
    expect(highestRisk([flag("high"), flag("critical"), flag("low")])).toBe("critical");
  });

  it.each([
    [[], "None", "neutral"],
    [[flag("low")], "Low", "neutral"],
    [[flag("medium")], "Medium", "warn"],
    [[flag("medium"), flag("high")], "High", "danger"],
    [[flag("critical")], "Critical", "critical"],
  ] as const)("flags → %s", (flags, label, tone) => {
    expect(riskBadge(flags)).toEqual({ label, tone });
  });

  it.each([
    [[flag("medium")], "Medium", "text-warn"],
    [[flag("high")], "High", "text-danger"],
    [[flag("critical")], "Critical", "bg-danger"],
  ] as const)("renders %s with token classes", (flags, label, tokenClass) => {
    render(<RiskBadge flags={flags} />);
    expect(screen.getByText(label).className).toContain(tokenClass);
  });
});

describe("severity and regulatory flag badges", () => {
  it("maps each severity to its token tone", () => {
    expect(severityBadge("low")).toEqual({ label: "Low", tone: "neutral" });
    expect(severityBadge("medium")).toEqual({ label: "Medium", tone: "warn" });
    expect(severityBadge("high")).toEqual({ label: "High", tone: "danger" });
    expect(severityBadge("critical")).toEqual({ label: "Critical", tone: "critical" });
  });

  it("flags RERA presence, Waqf and foreign-ownership restrictions", () => {
    expect(
      listingFlagBadges({ rera_number: "RERA-1", is_waqf: false, is_foreign_ownership_restricted: false }),
    ).toEqual([{ label: "RERA", tone: "primary" }]);
    expect(
      listingFlagBadges({ rera_number: null, is_waqf: true, is_foreign_ownership_restricted: true }),
    ).toEqual([
      { label: "No RERA", tone: "warn" },
      { label: "Waqf", tone: "warn" },
      { label: "Foreign restricted", tone: "neutral" },
    ]);
  });

  it("renders Waqf with the warn token", () => {
    render(
      <FlagBadges
        listing={{
          listing_id: "RYD-1", run_id: null, title_en: null, source_url: null, price_sar: null, area_sqm: null,
          price_per_sqm: 5000, district: "Olaya", property_type: "villa", rera_number: null, is_waqf: true,
          is_foreign_ownership_restricted: false, district_median_price_per_sqm: 7000,
          discount_vs_district_median_pct: 28.6, is_undervalued: true, is_price_outlier: false, outlier_reason: null,
          normalized_at: null, compliance_flags: [],
        }}
      />,
    );
    expect(screen.getByText("Waqf").className).toContain("text-warn");
  });
});

describe("outlier badge", () => {
  const base: AnalyticsListing = {
    listing_id: "BAYUT-88122933", run_id: null, title_en: null, source_url: null, price_sar: 6_200_000, area_sqm: 200,
    price_per_sqm: 31_000, district: "Al_Malqa", property_type: "villa", rera_number: null, is_waqf: false,
    is_foreign_ownership_restricted: true, district_median_price_per_sqm: 12_000, discount_vs_district_median_pct: -158,
    is_undervalued: false, is_price_outlier: true, outlier_reason: "price/m² 31,000 SAR is far above the median",
    normalized_at: null, compliance_flags: [],
  };

  it("maps flagged listings to a warn badge and others to nothing", () => {
    expect(outlierBadge(base)).toEqual({ label: "Suspect — verify", tone: "warn" });
    expect(outlierBadge({ is_price_outlier: false })).toBeNull();
  });

  it("renders the reason as a tooltip, and nothing when not flagged", () => {
    const { container, rerender } = render(<OutlierBadge listing={base} />);
    expect(screen.getByText("Suspect — verify").closest("span[title]")?.getAttribute("title")).toMatch(/31,000/);
    rerender(<OutlierBadge listing={{ ...base, is_price_outlier: false }} />);
    expect(container.textContent).toBe("");
  });
});
