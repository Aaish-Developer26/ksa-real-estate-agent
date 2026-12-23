import { Play } from "lucide-react";
import { type FormEvent, useId, useState } from "react";

import { useMeta, useRunConfig } from "../../api/hooks";
import type { RunCreateRequest } from "../../api/types";
import { Card } from "../ui/Card";
import { CardHeader } from "../ui/CardHeader";
import { SegmentedControl } from "../ui/SegmentedControl";
import { DistrictChecklist } from "./DistrictChecklist";

const DEFAULT_LISTINGS = 10;
const PRESELECTED_DISTRICTS = 3;

interface RunFormProps {
  onSubmit: (request: RunCreateRequest) => void;
  isSubmitting: boolean;
  submitError: Error | null;
  /** True while any run is queued or running. */
  runActive: boolean;
}

type RunMode = "demo" | "live";

const MODE_OPTIONS: readonly { value: RunMode; label: string }[] = [
  { value: "demo", label: "Demo" },
  { value: "live", label: "Live" },
];

function ModeHelp({ mode }: { mode: RunMode }) {
  return (
    <div className="flex flex-col gap-2 rounded-lg border border-border bg-surface-2 p-3 text-xs text-muted">
      {mode === "live" ? (
        <p>
          <span className="font-medium text-warn">Live</span> searches real listings with Brave Search and uses OpenAI
          credits for cleaning, analysis and risk.
        </p>
      ) : (
        <p>
          <span className="font-medium text-primary-light">Demo</span> uses the built-in mock listings — no search
          credits — but still calls the LLM for cleaning, analysis and risk.
        </p>
      )}
    </div>
  );
}

export function RunForm({ onSubmit, isSubmitting, submitError, runActive }: RunFormProps) {
  const listingsId = useId();
  const { data: config } = useRunConfig();
  // Offer every district seen in any run, demo or live.
  const { data: meta } = useMeta("all");
  const maxDistricts = config?.max_districts ?? 8;
  const maxListings = config?.max_listings_per_district ?? 50;
  // null until the user picks: until then, preselect the first few districts.
  const [picked, setPicked] = useState<string[] | null>(null);
  const [listings, setListings] = useState(DEFAULT_LISTINGS);
  const [mode, setMode] = useState<RunMode>("demo");
  const districts = picked ?? meta?.districts.slice(0, PRESELECTED_DISTRICTS).map((option) => option.district) ?? [];

  const invalid = districts.length === 0 || listings < 1 || listings > maxListings;
  const disabled = runActive || isSubmitting || invalid;
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!disabled) onSubmit({ districts, max_listings_per_district: listings, use_mock_data: mode === "demo" });
  };

  return (
    <Card className="flex min-w-0 flex-col">
      <CardHeader title="New run" subtitle="Sourcing → Cleaning → Analyst → Risk → Report" />
      <form onSubmit={submit} className="flex flex-col gap-4">
        <DistrictChecklist selected={districts} onChange={setPicked} max={maxDistricts} disabled={runActive} />
        <div className="flex flex-col gap-1">
          <label htmlFor={listingsId} className="text-xs font-medium text-muted">
            Listings per district (1–{maxListings})
          </label>
          <input
            id={listingsId}
            type="number"
            min={1}
            max={maxListings}
            value={listings}
            disabled={runActive}
            onChange={(event) => setListings(Number(event.target.value))}
            className="w-28 rounded-lg border border-border bg-surface-2 px-3 py-2 text-sm tabular-nums focus-visible:border-primary"
          />
        </div>
        <SegmentedControl label="Data source" value={mode} options={MODE_OPTIONS} onChange={setMode} />
        <ModeHelp mode={mode} />
        {submitError && (
          <p role="alert" className="text-sm text-danger">
            Couldn't start the run: {submitError.message}
          </p>
        )}
        <button
          type="submit"
          disabled={disabled}
          className="inline-flex items-center justify-center gap-2 rounded-lg bg-primary-dark px-4 py-2 text-sm font-semibold text-text transition hover:bg-primary hover:text-background hover:shadow-glow disabled:pointer-events-none disabled:opacity-50"
        >
          <Play className="size-4" aria-hidden="true" />
          {isSubmitting ? "Starting…" : runActive ? "A run is in progress" : `Start ${mode === "live" ? "Live" : "Demo"} run`}
        </button>
      </form>
    </Card>
  );
}
