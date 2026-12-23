/// <reference types="vitest/config" />
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: { port: 5173, strictPort: true },
  // Component tests opt into jsdom with a `// @vitest-environment jsdom` pragma.
  test: { environment: "node", include: ["src/**/*.test.{ts,tsx}"] },
});
