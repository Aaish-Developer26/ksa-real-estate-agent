import type { ReactNode } from "react";

export type Tone = "neutral" | "primary" | "warn" | "danger" | "critical";

const TONE_CLASSES: Record<Tone, string> = {
  neutral: "border-border bg-surface-2 text-muted",
  primary: "border-primary-dark bg-primary-dark/25 text-primary-light",
  warn: "border-warn/40 bg-warn/10 text-warn",
  danger: "border-danger/40 bg-danger/10 text-danger",
  critical: "border-danger bg-danger text-background",
};

interface BadgeProps {
  tone?: Tone;
  children: ReactNode;
}

export function Badge({ tone = "neutral", children }: BadgeProps) {
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs font-medium ${TONE_CLASSES[tone]}`}
    >
      {children}
    </span>
  );
}
