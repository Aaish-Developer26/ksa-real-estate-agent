import { ChartLine, Compass, LayoutDashboard, Play, type LucideIcon } from "lucide-react";
import type { ReactElement } from "react";

import { ExplorerPage } from "./pages/ExplorerPage";
import { OverviewPage } from "./pages/OverviewPage";
import { RunPage } from "./pages/RunPage";
import { TrendsPage } from "./pages/TrendsPage";

export interface AppRoute {
  path: string;
  title: string;
  icon: LucideIcon;
  element: ReactElement;
}

/** Single source of truth for sidebar nav, page titles and router children. */
export const APP_ROUTES: readonly AppRoute[] = [
  { path: "/", title: "Overview", icon: LayoutDashboard, element: <OverviewPage /> },
  { path: "/explorer", title: "Market Explorer", icon: Compass, element: <ExplorerPage /> },
  { path: "/trends", title: "Price Trends", icon: ChartLine, element: <TrendsPage /> },
  { path: "/run", title: "Run Pipeline", icon: Play, element: <RunPage /> },
];
