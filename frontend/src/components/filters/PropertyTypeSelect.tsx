import { useMeta } from "../../api/hooks";
import type { DataMode } from "../../api/types";
import { humanize } from "../../lib/format";
import { type SelectOption, SelectField } from "../ui/SelectField";

interface PropertyTypeSelectProps {
  mode: DataMode;
  value: string;
  onChange: (propertyType: string) => void;
}

export function PropertyTypeSelect({ mode, value, onChange }: PropertyTypeSelectProps) {
  const { data, isPending } = useMeta(mode);
  const types = data?.property_types.map((option) => option.property_type) ?? [];
  const known = value === "" || types.includes(value) ? types : [value, ...types];
  const options: SelectOption[] = [
    { value: "", label: isPending ? "Loading types…" : "All types" },
    ...known.map((type) => ({ value: type, label: humanize(type) })),
  ];
  return <SelectField label="Property type" value={value} options={options} onChange={onChange} />;
}
