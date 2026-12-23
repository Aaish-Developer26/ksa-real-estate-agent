import type { ProgressStatus } from "../../lib/runTimeline";
import { Badge, type Tone } from "../ui/Badge";

const STATUS: Record<ProgressStatus, { label: string; tone: Tone }> = {
  idle: { label: "Not started", tone: "neutral" },
  queued: { label: "Queued", tone: "neutral" },
  running: { label: "Running", tone: "primary" },
  completed: { label: "Completed", tone: "primary" },
  completed_no_data: { label: "No usable listings", tone: "warn" },
  failed: { label: "Failed", tone: "danger" },
};

export function RunStatusBadge({ status }: { status: ProgressStatus }) {
  const { label, tone } = STATUS[status];
  return <Badge tone={tone}>{label}</Badge>;
}
