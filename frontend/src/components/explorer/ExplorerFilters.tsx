import { RotateCcw } from "lucide-react";

import { useMeta } from "../../api/hooks";
import type { DataMode } from "../../api/types";
import { useDebouncedDraft } from "../../hooks/useDebouncedDraft";
import { undervaluedRuleLabel } from "../../lib/valuation";
import { DistrictSelect } from "../filters/DistrictSelect";
import { PropertyTypeSelect } from "../filters/PropertyTypeSelect";
import { RangeField } from "../ui/RangeField";
import { SegmentedControl } from "../ui/SegmentedControl";
import { Switch } from "../ui/Switch";
import { type ExplorerState, FILTER_DEFAULTS, MAX_MIN_DISCOUNT, PAGE_SIZES, hasActiveFilters } from "./explorerParams";

const SIZE_OPTIONS = PAGE_SIZES.map((value) => ({ value, label: value }));

interface ExplorerFiltersProps {
  mode: DataMode;
  state: ExplorerState;
  onChange: (patch: Partial<ExplorerState>) => void;
}

/** Every filter change returns to page 1. */
export function ExplorerFilters({ mode, state, onChange }: ExplorerFiltersProps) {
  const { data: meta } = useMeta(mode);
  const [minDiscount, setMinDiscount] = useDebouncedDraft(state.minDiscount, (value) =>
    onChange({ minDiscount: value, page: 1 }),
  );

  return (
    <div className="flex flex-wrap items-end gap-x-6 gap-y-4">
      <DistrictSelect mode={mode} value={state.district} onChange={(district) => onChange({ district, page: 1 })} />
      <PropertyTypeSelect mode={mode} value={state.type} onChange={(type) => onChange({ type, page: 1 })} />
      <Switch
        label="Undervalued only"
        description={undervaluedRuleLabel(meta?.undervalued_threshold_pct)}
        checked={state.undervalued}
        onChange={(undervalued) => onChange({ undervalued, page: 1 })}
      />
      <RangeField
        label="Min discount vs median"
        value={minDiscount}
        min={0}
        max={MAX_MIN_DISCOUNT}
        step={5}
        onChange={setMinDiscount}
        format={(value) => `${value}%`}
      />
      <SegmentedControl label="Rows" value={state.size} options={SIZE_OPTIONS} onChange={(size) => onChange({ size, page: 1 })} />
      {hasActiveFilters(state) && (
        <button
          type="button"
          onClick={() => onChange(FILTER_DEFAULTS)}
          className="inline-flex items-center gap-1.5 rounded-lg px-2 py-2 text-sm text-muted transition hover:text-primary-light"
        >
          <RotateCcw className="size-4" aria-hidden="true" /> Reset filters
        </button>
      )}
    </div>
  );
}
