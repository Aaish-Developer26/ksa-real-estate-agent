import { useHealth } from "../../api/hooks";

interface HealthView {
  label: string;
  dot: string;
  detail: string;
}

function useHealthView(): HealthView {
  const { data, isPending, isError } = useHealth();
  if (isPending) return { label: "Checking API…", dot: "bg-muted animate-pulse", detail: "" };
  if (isError) return { label: "API offline", dot: "bg-danger", detail: "GET /health failed" };
  const detail = `database: ${data.database} · redis: ${data.redis}`;
  if (data.status === "healthy") {
    return { label: "API online", dot: "bg-primary-light shadow-glow", detail };
  }
  return { label: "API degraded", dot: "bg-warn", detail };
}

/** Status dot fed by GET /health, polled every 15 s. */
export function HealthIndicator() {
  const { label, dot, detail } = useHealthView();
  return (
    <div
      role="status"
      title={detail || undefined}
      className="flex items-center gap-2 rounded-full border border-border bg-surface px-3 py-1 text-xs text-muted"
    >
      <span className={`size-2 rounded-full ${dot}`} aria-hidden="true" />
      {label}
    </div>
  );
}
