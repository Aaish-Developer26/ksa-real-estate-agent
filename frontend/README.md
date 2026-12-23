# Riyadh RE Agent — Dashboard

React 18 + TypeScript + Vite dashboard for the KSA Real Estate Investment
Agent. Reads the FastAPI analytics API (`/api/v1/analytics/*`).

**Stack:** Vite · Tailwind CSS v4 (`@tailwindcss/vite`) · React Router ·
TanStack Query · ECharts · lucide-react · Vitest

## Run (Windows PowerShell)

Requires Node.js 20.19+ or 22.12+. Start the backend first (see the root
README) so `http://127.0.0.1:8000/health` responds.

```powershell
cd frontend
Copy-Item .env.example .env   # optional — defaults to http://127.0.0.1:8000
npm install
npm run dev                   # http://localhost:5173
```

Open **http://localhost:5173** (not `127.0.0.1`): the backend's default
`CORS_ORIGINS` only allows `http://localhost:5173`.

## Scripts

| Command             | What it does                          |
| ------------------- | ------------------------------------- |
| `npm run dev`       | Dev server on port 5173 (strict)      |
| `npm run build`     | Type-check + production build → dist/ |
| `npm run preview`   | Serve the production build            |
| `npm run typecheck` | `tsc -b` only                         |
| `npm test`          | Vitest unit tests                     |

## Configuration

| Variable            | Default                 | Purpose                         |
| ------------------- | ----------------------- | ------------------------------- |
| `VITE_API_BASE_URL` | `http://127.0.0.1:8000` | FastAPI base URL, no trailing / |

## Structure

```
src/
  api/          fetch wrapper + ApiError, backend-mirrored types, React Query hooks
  components/
    layout/     AppLayout, Sidebar, HealthIndicator (polls /health every 15 s)
    ui/         Card, StatCard, Badge, Skeleton, EmptyState, ErrorState
  lib/          number/currency/date formatting
  pages/        Overview (live KPIs), Explorer, Trends, Run (placeholders)
  routes.tsx    nav + router config (single source of truth)
  index.css     Tailwind import + theme tokens (@theme)
```

Colors live only in `src/index.css` as Tailwind theme tokens
(`bg-surface`, `text-muted`, `shadow-glow`, …). Components never use hex values.
`src/api/types.ts` mirrors `src/api/schemas/analytics.py` in the backend.
Keep the field names identical.
