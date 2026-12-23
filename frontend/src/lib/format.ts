const integerFormat = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });

const sarFormat = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "SAR",
  maximumFractionDigits: 0,
});

const sarCompactFormat = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "SAR",
  notation: "compact",
  maximumFractionDigits: 1,
});

const dateTimeFormat = new Intl.DateTimeFormat("en-GB", {
  dateStyle: "medium",
  timeStyle: "short",
});

const dateFormat = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeZone: "UTC" });

const dayMonthFormat = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });

const EMPTY_VALUE = "—";

export function formatInteger(value: number | null): string {
  return value === null ? EMPTY_VALUE : integerFormat.format(value);
}

/** Rounded SAR, e.g. "SAR 7,500". Null renders as an em dash. */
export function formatSar(value: number | null): string {
  return value === null ? EMPTY_VALUE : sarFormat.format(value);
}

/** Compact SAR for axis/legend ticks, e.g. "SAR 9.5K". */
export function formatSarCompact(value: number): string {
  return sarCompactFormat.format(value);
}

export function formatDateTime(iso: string | null): string {
  return iso === null ? EMPTY_VALUE : dateTimeFormat.format(new Date(iso));
}

/** Calendar date of a UTC bucket, e.g. "4 Nov 2026" (UTC so buckets never shift a day). */
export function formatDate(value: number | string): string {
  return dateFormat.format(new Date(value));
}

/** Short axis date, e.g. "4 Nov" (UTC). */
export function formatDayMonth(value: number): string {
  return dayMonthFormat.format(new Date(value));
}

/** Signed percent with one decimal, e.g. "+3.2%"; null renders as an em dash. */
export function formatSignedPercent(value: number | null): string {
  if (value === null) return EMPTY_VALUE;
  const rounded = Math.round(value * 10) / 10;
  return `${rounded > 0 ? "+" : ""}${rounded.toFixed(1)}%`;
}

/** Step / run duration: "850 ms", "4.2 s", "2m 05s"; null renders as an em dash. */
export function formatDuration(ms: number | null): string {
  if (ms === null) return EMPTY_VALUE;
  if (ms < 1_000) return `${Math.round(ms)} ms`;
  if (ms < 60_000) return `${(ms / 1_000).toFixed(1)} s`;
  const totalSeconds = Math.round(ms / 1_000);
  return `${Math.floor(totalSeconds / 60)}m ${String(totalSeconds % 60).padStart(2, "0")}s`;
}

/** "Al_Malqa" → "Al Malqa", "apartment" → "Apartment". */
export function humanize(value: string): string {
  const spaced = value.replace(/_/g, " ");
  return spaced.charAt(0).toUpperCase() + spaced.slice(1);
}
