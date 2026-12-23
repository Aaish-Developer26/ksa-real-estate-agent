interface SwitchProps {
  label: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
  description?: string;
}

export function Switch({ label, checked, onChange, description }: SwitchProps) {
  return (
    <div className="flex flex-col gap-1">
      <span className="text-xs font-medium text-muted" aria-hidden="true">
        {label}
      </span>
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        aria-label={label}
        onClick={() => onChange(!checked)}
        className="inline-flex items-center gap-2 rounded-lg px-1 py-2 text-sm"
      >
        <span
          className={`relative h-5 w-9 rounded-full border transition ${checked ? "border-primary bg-primary-dark shadow-glow" : "border-border bg-surface-2"}`}
        >
          <span
            className={`absolute top-0.5 size-3.5 rounded-full transition-all ${checked ? "left-4.5 bg-primary-light" : "left-0.5 bg-muted"}`}
          />
        </span>
        {description !== undefined && <span className="text-muted">{description}</span>}
      </button>
    </div>
  );
}
