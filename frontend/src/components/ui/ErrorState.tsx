import { RefreshCw, TriangleAlert } from "lucide-react";

interface ErrorStateProps {
  title: string;
  message: string;
  onRetry: () => void;
  isRetrying?: boolean;
}

/** Unframed error block — place inside a Card. Lays out by its own width (container query). */
export function ErrorState({ title, message, onRetry, isRetrying = false }: ErrorStateProps) {
  return (
    <div role="alert" className="@container rounded-xl border border-danger/40 bg-danger/5 p-4">
      <div className="flex flex-col items-start gap-3 @md:flex-row @md:items-center">
        <TriangleAlert className="size-5 shrink-0 text-danger" aria-hidden="true" />
        <div className="flex-1">
          <p className="font-medium">{title}</p>
          <p className="text-sm text-muted">{message}</p>
        </div>
        <button
          type="button"
          onClick={onRetry}
          disabled={isRetrying}
          className="inline-flex items-center gap-2 rounded-lg border border-primary-dark bg-primary-dark/30 px-3 py-1.5 text-sm font-medium text-primary-light transition hover:shadow-glow disabled:opacity-60"
        >
          <RefreshCw className={`size-4 ${isRetrying ? "animate-spin" : ""}`} aria-hidden="true" />
          {isRetrying ? "Retrying…" : "Retry"}
        </button>
      </div>
    </div>
  );
}
