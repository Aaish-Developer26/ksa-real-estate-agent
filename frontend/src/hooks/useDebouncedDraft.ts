import { useEffect, useRef, useState } from "react";

/**
 * Local draft of a committed value (e.g. a URL param) for high-frequency
 * inputs like sliders: the draft updates instantly, `commit` runs once the
 * input settles, and external changes to `value` reset the draft.
 */
export function useDebouncedDraft<T>(value: T, commit: (value: T) => void, delayMs = 250) {
  const [draft, setDraft] = useState(value);
  const commitRef = useRef(commit);
  commitRef.current = commit;

  useEffect(() => setDraft(value), [value]);

  useEffect(() => {
    if (Object.is(draft, value)) return undefined;
    const timer = setTimeout(() => commitRef.current(draft), delayMs);
    return () => clearTimeout(timer);
  }, [draft, value, delayMs]);

  return [draft, setDraft] as const;
}
