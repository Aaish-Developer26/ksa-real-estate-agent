import { Building } from "lucide-react";
import { NavLink } from "react-router-dom";

import { useDataMode } from "../../hooks/useDataMode";
import { withDataMode } from "../../lib/dataMode";
import { APP_ROUTES } from "../../routes";

const LINK_BASE = "flex items-center gap-3 rounded-xl px-3 py-2 text-sm font-medium transition";
const LINK_ACTIVE = "bg-surface-2 text-primary-light shadow-glow";
const LINK_IDLE = "text-muted hover:bg-surface-2 hover:text-text";

export function Sidebar() {
  const [mode] = useDataMode();
  return (
    <aside className="flex w-60 shrink-0 flex-col gap-6 border-r border-border bg-surface px-4 py-5">
      <div className="flex items-center gap-2 px-2">
        <div className="rounded-lg bg-primary-dark/40 p-1.5 text-primary-light">
          <Building className="size-5" aria-hidden="true" />
        </div>
        <span className="font-semibold tracking-tight">Riyadh RE Agent</span>
      </div>
      <nav aria-label="Main" className="flex flex-col gap-1">
        {APP_ROUTES.map(({ path, title, icon: Icon }) => (
          <NavLink
            key={path}
            to={withDataMode(path, mode)}
            end={path === "/"}
            className={({ isActive }) => `${LINK_BASE} ${isActive ? LINK_ACTIVE : LINK_IDLE}`}
          >
            <Icon className="size-4" aria-hidden="true" />
            {title}
          </NavLink>
        ))}
      </nav>
    </aside>
  );
}
