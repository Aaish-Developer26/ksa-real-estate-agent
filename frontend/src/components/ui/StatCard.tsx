import type { LucideIcon } from "lucide-react";

import { Badge, type Tone } from "./Badge";
import { Card } from "./Card";
import { Skeleton } from "./Skeleton";

interface StatCardProps {
  label: string;
  value: string;
  icon: LucideIcon;
  hint?: string;
  tone?: Tone;
}

export function StatCard({ label, value, icon: Icon, hint, tone = "neutral" }: StatCardProps) {
  return (
    <Card className="flex flex-col gap-3">
      <div className="flex items-center justify-between text-sm text-muted">
        <span>{label}</span>
        <Icon className="size-4 text-primary" aria-hidden="true" />
      </div>
      <p className="text-2xl font-semibold tracking-tight tabular-nums">{value}</p>
      {hint !== undefined && (
        <div>
          <Badge tone={tone}>{hint}</Badge>
        </div>
      )}
    </Card>
  );
}

export function StatCardSkeleton() {
  return (
    <Card className="flex flex-col gap-3" aria-busy="true">
      <Skeleton className="h-4 w-24" />
      <Skeleton className="h-8 w-32" />
      <Skeleton className="h-5 w-20 rounded-full" />
    </Card>
  );
}
