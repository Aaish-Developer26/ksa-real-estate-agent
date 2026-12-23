import { ExternalLink } from "lucide-react";

import { humanize } from "../../lib/format";
import { safeHttpUrl } from "../../lib/url";

interface SourceLinkProps {
  url: string | null;
  district: string;
  /** Show "View source" text next to the icon (used in the details drawer). */
  withText?: boolean;
}

export function SourceLink({ url, district, withText = false }: SourceLinkProps) {
  const href = safeHttpUrl(url);
  if (href === null) return withText ? <span className="text-muted">No source link</span> : <span className="sr-only">No source</span>;
  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      aria-label={withText ? undefined : `Open source listing in ${humanize(district)}`}
      className="inline-flex items-center gap-1.5 rounded-md p-0.5 text-muted transition hover:text-primary-light focus-visible:shadow-glow"
    >
      <ExternalLink className="size-4" aria-hidden="true" />
      {withText && <span className="text-sm">View source listing</span>}
    </a>
  );
}
