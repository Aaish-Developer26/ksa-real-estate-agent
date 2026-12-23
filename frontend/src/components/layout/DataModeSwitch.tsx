import { useDataMode } from "../../hooks/useDataMode";
import { DATA_MODE_LABELS, DATA_MODES } from "../../lib/dataMode";
import { SegmentedControl } from "../ui/SegmentedControl";

const OPTIONS = DATA_MODES.map((value) => ({ value, label: DATA_MODE_LABELS[value] }));

/** Live (real runs) / Demo (mock runs + seeded history) / All — applies to every analytics view. */
export function DataModeSwitch() {
  const [mode, setMode] = useDataMode();
  return (
    <div className="[&_legend]:sr-only">
      <SegmentedControl label="Data mode" value={mode} options={OPTIONS} onChange={setMode} />
    </div>
  );
}
