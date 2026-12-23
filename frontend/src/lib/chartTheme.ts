/**
 * ECharts theme built from the Tailwind tokens in src/index.css.
 * Canvas charts can't use CSS classes, so tokens are read from the
 * `--color-*` custom properties at first use (after the stylesheet loads).
 */

const TOKEN_NAMES = [
  "background",
  "surface",
  "surface-2",
  "border",
  "primary",
  "primary-light",
  "primary-dark",
  "text",
  "muted",
] as const;

export type ChartToken = (typeof TOKEN_NAMES)[number];
export type ChartTokens = Readonly<Record<ChartToken, string>>;
export type EChartsTheme = Readonly<Record<string, unknown>>;

export interface ChartTheme {
  tokens: ChartTokens;
  echarts: EChartsTheme;
  fontFamily: string;
  /** Sequential low → high ramp: deep teal (recedes into the dark surface) → primary-light. */
  sequentialRamp: string[];
}

/** Low end of the ramp: primary-dark pulled toward the surface for a wider lightness range. */
const RAMP_FLOOR_SURFACE_MIX = 0.35;

function channels(hex: string): number[] {
  return [1, 3, 5].map((i) => Number.parseInt(hex.slice(i, i + 2), 16));
}

function mixHex(from: string, to: string, amount: number): string {
  const a = channels(from);
  const b = channels(to);
  const mixed = a.map((value, i) => Math.round(value + ((b[i] ?? value) - value) * amount));
  return `#${mixed.map((value) => value.toString(16).padStart(2, "0")).join("")}`;
}

/** `#rrggbb` → `rgba(r, g, b, alpha)` for canvas gradients. */
export function withAlpha(hex: string, alpha: number): string {
  return `rgba(${channels(hex).join(", ")}, ${alpha})`;
}

function readTokens(): ChartTokens {
  const styles = getComputedStyle(document.documentElement);
  const entries = TOKEN_NAMES.map((name) => {
    const value = styles.getPropertyValue(`--color-${name}`).trim();
    return [name, value] as const;
  });
  return Object.fromEntries(entries) as Record<ChartToken, string>;
}

function buildEchartsTheme(t: ChartTokens, fontFamily: string): EChartsTheme {
  const axis = {
    axisLine: { show: true, lineStyle: { color: t.border } },
    axisTick: { show: false },
    axisLabel: { color: t.muted },
    splitLine: { show: false },
  };
  return {
    backgroundColor: "transparent",
    textStyle: { color: t.text, fontFamily },
    categoryAxis: axis,
    valueAxis: { ...axis, splitLine: { show: true, lineStyle: { color: t.border } } },
    tooltip: {
      backgroundColor: t["surface-2"],
      borderColor: t.border,
      borderWidth: 1,
      padding: [8, 12],
      textStyle: { color: t.text, fontFamily, fontSize: 12 },
      extraCssText: "border-radius: 12px;",
    },
    visualMap: { textStyle: { color: t.muted } },
  };
}

let cached: ChartTheme | null = null;

export function getChartTheme(): ChartTheme {
  if (cached === null) {
    const tokens = readTokens();
    const fontFamily = getComputedStyle(document.body).fontFamily;
    const sequentialRamp = [
      mixHex(tokens["primary-dark"], tokens.surface, RAMP_FLOOR_SURFACE_MIX),
      tokens["primary-dark"],
      tokens.primary,
      tokens["primary-light"],
    ];
    cached = { tokens, fontFamily, sequentialRamp, echarts: buildEchartsTheme(tokens, fontFamily) };
  }
  return cached;
}
