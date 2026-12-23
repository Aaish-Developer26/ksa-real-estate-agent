import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { Navigate, RouterProvider, createBrowserRouter } from "react-router-dom";

import { ApiError } from "./api/client";
import { AppLayout } from "./components/layout/AppLayout";
import "./index.css";
import { APP_ROUTES } from "./routes";

const MAX_RETRIES = 1;

/** Retry network failures and 5xx once; a 4xx (404, 422, …) won't change on retry. */
function shouldRetry(failureCount: number, error: Error): boolean {
  const clientError = error instanceof ApiError && error.status !== null && error.status < 500;
  return !clientError && failureCount < MAX_RETRIES;
}

const queryClient = new QueryClient({
  defaultOptions: {
    queries: { retry: shouldRetry, staleTime: 30_000, refetchOnWindowFocus: false },
  },
});

const router = createBrowserRouter([
  {
    element: <AppLayout />,
    children: [
      ...APP_ROUTES.map(({ path, element }) => ({ path, element })),
      { path: "*", element: <Navigate to="/" replace /> },
    ],
  },
]);

const rootElement = document.getElementById("root");
if (!rootElement) throw new Error("Root element #root not found");

createRoot(rootElement).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  </StrictMode>,
);
