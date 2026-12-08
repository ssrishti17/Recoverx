import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Local dev only. API base URL is read from VITE_API_BASE_URL at runtime
// (see src/api/client.ts) — no proxy needed since the FastAPI backend already
// configures narrow CORS for any http://localhost:<port>/127.0.0.1:<port>
// origin (see recoverx/api/app.py).
//
// host: true + allowedHosts: true let the dev server accept requests
// arriving through a remote preview proxy (a different Host header than
// "localhost"), which Vite's built-in host-header check would otherwise
// reject with "Blocked request. This host is not allowed." This is a
// local/demo-only relaxation, not a production configuration.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    host: true,
    allowedHosts: true,
  },
  // `vite preview` (serves the production build, no dev-time WebSocket/HMR
  // channel at all) is the more robust choice behind a remote preview proxy
  // that may not forward WebSocket upgrades cleanly. Same host relaxation
  // as `server` above, for the same reason.
  preview: {
    host: true,
    allowedHosts: true,
  },
});
