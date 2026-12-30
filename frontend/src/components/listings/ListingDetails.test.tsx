// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import type { ListingDetail } from "../../api/types";
import { ListingDetails } from "./ListingDetails";

afterEach(cleanup);

const LISTING: ListingDetail = {
  listing_id: "BAYUT-88100288", run_id: "r", title_en: "Villa in Al Malqa", source_url: "https://www.bayut.sa/x",
  price_sar: 3_800_000, area_sqm: 340, price_per_sqm: 11_176, district: "Al_Malqa", property_type: "villa",
  is_waqf: false, ad_licence_number: null, district_median_price_per_sqm: 12_000, benchmark_listing_count: 6,
  discount_vs_district_median_pct: 6.9, is_undervalued: false, is_price_outlier: false, outlier_reason: null,
  normalized_at: null, compliance_flags: [],
};

describe("ListingDetails (6E.3d)", () => {
  it("shows a zone note and no RERA or foreign-ownership claims", () => {
    const { container } = render(<ListingDetails listing={LISTING} />);
    expect(screen.getByText("Zone: verify")).toBeTruthy();
    const text = container.textContent ?? "";
    expect(text).toMatch(/REGA-designated zones/);
    expect(text).not.toMatch(/RERA/);
    expect(text).not.toMatch(/Foreign/);
  });

  it("shows a licence number from the listing text as unverified text", () => {
    render(<ListingDetails listing={{ ...LISTING, ad_licence_number: "7200123456" }} />);
    expect(screen.getByText("Ad licence (as listed)").nextSibling?.textContent).toBe("7200123456");
    expect(screen.getByText(/advertisement licence inquiry/)).toBeTruthy();
  });

  it("says when no licence number was shown", () => {
    render(<ListingDetails listing={LISTING} />);
    expect(screen.getByText("Ad licence (as listed)").nextSibling?.textContent).toBe("Not shown");
  });
});

describe("ListingDetails benchmark (6E.3e)", () => {
  it("shows the median and how many listings it uses", () => {
    render(<ListingDetails listing={LISTING} />);
    expect(screen.getByText("District benchmark / m²").nextSibling?.textContent).toMatch(/12,000 \(median of 6 listings\)$/);
  });

  it("explains a missing benchmark", () => {
    render(
      <ListingDetails
        listing={{ ...LISTING, district_median_price_per_sqm: null, benchmark_listing_count: null, discount_vs_district_median_pct: null }}
      />,
    );
    expect(screen.getByText("No benchmark — too few listings in this district")).toBeTruthy();
    expect(screen.getByText("No benchmark")).toBeTruthy();
  });
});
