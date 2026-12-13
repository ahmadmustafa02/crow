import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

const API = process.env.CROW_API_URL ?? "http://127.0.0.1:8000";

// The console calls /api on its own address, so the refresh cookie stays same-site.
const proxy = {
  "/api": { target: API, rewrite: (path: string) => path.replace(/^\/api/, "") },
};

export default defineConfig({
  plugins: [react()],
  server: { host: "127.0.0.1", port: 5173, strictPort: true, proxy },
  preview: { host: "127.0.0.1", port: 5173, strictPort: true, proxy },
  test: { environment: "jsdom", globals: false, include: ["tests/**/*.test.{ts,tsx}"] },
});
