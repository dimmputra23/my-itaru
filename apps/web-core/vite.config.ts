import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// Semua permintaan lewat security-edge (ADR-0013). Dev: proxy ke edge lokal agar cookie sesi same-origin.
const EDGE_URL = process.env.EDGE_URL ?? "http://127.0.0.1:8100";
const proxied = ["/api", "/auth", "/portal/auth", "/admin", "/documents", "/v/", "/health"];

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    strictPort: true,
    proxy: Object.fromEntries(proxied.map((p) => [p, { target: EDGE_URL, changeOrigin: false }])),
  },
  test: {
    environment: "jsdom",
    globals: false,
  },
});
