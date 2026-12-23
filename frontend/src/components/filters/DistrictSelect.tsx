import { useMeta } from "../../api/hooks";
import type { DataMode } from "../../api/types";
import { humanize } from "../../lib/format";
import { type SelectOption, SelectField } from "../ui/SelectField";

interface DistrictSelectProps {
  mode: DataMode;
  value: string;
  onChange: (district: string) => void;
}

/** "" means all districts. A district from the URL that the API doesn't list is still shown. */
export function DistrictSelect({ mode, value, onChange }: DistrictSelectProps) {
  const { data, isPending } = useMeta(mode);
  const districts = data?.districts.map((option) => option.district) ?? [];
  const known = value === "" || districts.includes(value) ? districts : [value, ...districts];
  const options: SelectOption[] = [
    { value: "", label: isPending ? "Loading districts…" : "All districts" },
    ...known.map((district) => ({ value: district, label: humanize(district) })),
  ];
  return <SelectField label="District" value={value} options={options} onChange={onChange} />;
}
