import { useId } from "react";

import type { SelectOption } from "./SelectField";

interface SegmentedControlProps<T extends string> {
  label: string;
  value: T;
  options: readonly (SelectOption & { value: T })[];
  onChange: (value: T) => void;
}

/** Native radio group (arrow keys move the selection), styled as a segmented button row. */
export function SegmentedControl<T extends string>({ label, value, options, onChange }: SegmentedControlProps<T>) {
  const name = useId();
  return (
    <fieldset className="flex flex-col gap-1">
      <legend className="mb-1 text-xs font-medium text-muted">{label}</legend>
      <div className="inline-flex rounded-lg border border-border bg-surface-2 p-0.5">
        {options.map((option) => (
          <label
            key={option.value}
            className="cursor-pointer rounded-md px-3 py-1.5 text-sm text-muted transition hover:text-text has-checked:bg-primary-dark/40 has-checked:text-primary-light has-focus-visible:shadow-glow"
          >
            <input
              type="radio"
              name={name}
              value={option.value}
              checked={option.value === value}
              onChange={() => onChange(option.value)}
              className="sr-only"
            />
            {option.label}
          </label>
        ))}
      </div>
    </fieldset>
  );
}
