import { useMeta } from "../../api/hooks";
import { humanize } from "../../lib/format";
import { Skeleton } from "../ui/Skeleton";

interface DistrictChecklistProps {
  selected: readonly string[];
  onChange: (districts: string[]) => void;
  max: number;
  disabled: boolean;
}

/** Multi-select as a native checkbox group (keyboard and screen-reader friendly). */
export function DistrictChecklist({ selected, onChange, max, disabled }: DistrictChecklistProps) {
  // Every district seen in any run (demo or live) can be requested.
  const { data, isPending, error } = useMeta("all");
  const districts = data?.districts.map((option) => option.district) ?? [];
  const toggle = (district: string, checked: boolean) =>
    onChange(checked ? [...selected, district] : selected.filter((value) => value !== district));

  return (
    <fieldset disabled={disabled} className="flex flex-col gap-2">
      <legend className="mb-1 flex w-full items-center justify-between text-xs font-medium text-muted">
        <span>
          Districts ({selected.length}/{max} max)
        </span>
        <span className="flex gap-2">
          <button type="button" className="hover:text-primary-light" onClick={() => onChange(districts.slice(0, max))}>
            Select all
          </button>
          <button type="button" className="hover:text-primary-light" onClick={() => onChange([])}>
            Clear
          </button>
        </span>
      </legend>
      {isPending && <Skeleton className="h-24 w-full" />}
      {error && <p className="text-sm text-danger">Couldn't load districts: {error.message}</p>}
      {data && districts.length === 0 && <p className="text-sm text-muted">No districts yet — run once to populate.</p>}
      <div className="grid grid-cols-2 gap-1">
        {districts.map((district) => {
          const checked = selected.includes(district);
          return (
            <label
              key={district}
              className="flex cursor-pointer items-center gap-2 rounded-lg px-2 py-1.5 text-sm transition hover:bg-surface-2 has-checked:text-primary-light has-focus-visible:shadow-glow"
            >
              <input
                type="checkbox"
                checked={checked}
                disabled={!checked && selected.length >= max}
                onChange={(event) => toggle(district, event.target.checked)}
                className="size-4 accent-primary"
              />
              {humanize(district)}
            </label>
          );
        })}
      </div>
    </fieldset>
  );
}
