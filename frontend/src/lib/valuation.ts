/** Labels for the UNDERVALUED_DISCOUNT setting (served by /analytics/meta). */

/** "20" for 20, "17.5" for 17.5. */
function formatPct(pct: number): string {
  return Number.isInteger(pct) ? String(pct) : pct.toFixed(1);
}

/** Explorer switch hint: "≥ 20% below median"; generic until /meta has loaded. */
export function undervaluedRuleLabel(thresholdPct: number | undefined): string {
  return thresholdPct === undefined ? "Below the district median" : `≥ ${formatPct(thresholdPct)}% below median`;
}

/** Empty-state sentence for the "Top undervalued" card. */
export function noUndervaluedText(thresholdPct: number | undefined): string {
  const amount = thresholdPct === undefined ? "far enough" : `at least ${formatPct(thresholdPct)}%`;
  return `No listing is currently ${amount} below its district median price per m².`;
}

/** Heatmap card subtitle: the heatmap is not the benchmark (it keeps outliers). */
export const HEATMAP_SUBTITLE =
  "Median price per m² (SAR) by district and property type — all valid listings, outliers included";
