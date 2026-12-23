import { Play } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import type { DataMode } from "../../api/types";
import { EmptyState } from "./EmptyState";

interface ModeEmptyStateProps {
  mode: DataMode;
  /** Shown in Demo / All modes, or when Live has data but this view is empty. */
  fallback: ReactNode;
}

/** In Live mode an empty view means no live run has been made yet; say so and point to the Run page. */
export function ModeEmptyState({ mode, fallback }: ModeEmptyStateProps) {
  if (mode !== "live") return fallback;
  return (
    <EmptyState
      icon={Play}
      title="No live data yet"
      description="Start a Live run."
      action={
        <Link
          to="/run"
          className="inline-flex items-center gap-2 rounded-lg border border-primary-dark bg-primary-dark/30 px-3 py-1.5 text-sm font-medium text-primary-light transition hover:shadow-glow"
        >
          <Play className="size-4" aria-hidden="true" /> Go to Run Pipeline
        </Link>
      }
    />
  );
}
