import { ChevronLeft, ChevronRight } from "lucide-react";

import { formatInteger } from "../../lib/format";

interface PaginationProps {
  page: number;
  pageSize: number;
  total: number;
  onPageChange: (page: number) => void;
  isFetching?: boolean;
}

const BUTTON =
  "inline-flex items-center gap-1 rounded-lg border border-border bg-surface-2 px-3 py-1.5 text-sm transition hover:border-primary-dark hover:text-primary-light disabled:pointer-events-none disabled:opacity-40";

export function pageCount(total: number, pageSize: number): number {
  return Math.max(1, Math.ceil(total / pageSize));
}

export function Pagination({ page, pageSize, total, onPageChange, isFetching = false }: PaginationProps) {
  const pages = pageCount(total, pageSize);
  const first = total === 0 ? 0 : (page - 1) * pageSize + 1;
  const last = Math.min(page * pageSize, total);

  return (
    <nav aria-label="Pagination" className="flex flex-wrap items-center justify-between gap-3 text-sm">
      <p className="text-muted" aria-live="polite">
        {formatInteger(first)}–{formatInteger(last)} of {formatInteger(total)}
        {isFetching && <span className="ml-2 text-primary-light">Updating…</span>}
      </p>
      <div className="flex items-center gap-2">
        <button type="button" className={BUTTON} disabled={page <= 1} onClick={() => onPageChange(page - 1)}>
          <ChevronLeft className="size-4" aria-hidden="true" /> Previous
        </button>
        <span className="tabular-nums text-muted">
          Page {page} / {pages}
        </span>
        <button type="button" className={BUTTON} disabled={page >= pages} onClick={() => onPageChange(page + 1)}>
          Next <ChevronRight className="size-4" aria-hidden="true" />
        </button>
      </div>
    </nav>
  );
}
