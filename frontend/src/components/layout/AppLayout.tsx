import { Outlet, useLocation } from "react-router-dom";

import { APP_ROUTES } from "../../routes";
import { DataModeSwitch } from "./DataModeSwitch";
import { HealthIndicator } from "./HealthIndicator";
import { Sidebar } from "./Sidebar";

export function AppLayout() {
  const { pathname } = useLocation();
  const title = APP_ROUTES.find((route) => route.path === pathname)?.title ?? "Riyadh RE Agent";

  return (
    <div className="flex h-full">
      <Sidebar />
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex flex-wrap items-center justify-between gap-3 border-b border-border px-8 py-4">
          <h1 className="text-lg font-semibold tracking-tight">{title}</h1>
          <div className="flex items-center gap-4">
            {/* Runs choose their own Demo/Live mode; the switch filters analytics views. */}
            {pathname !== "/run" && <DataModeSwitch />}
            <HealthIndicator />
          </div>
        </header>
        <main className="flex-1 overflow-y-auto px-8 py-6">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
