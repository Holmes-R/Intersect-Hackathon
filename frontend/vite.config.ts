import { readFileSync } from "node:fs";
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Local dev: `npm run dev` proxies /api to the FastAPI service on :8000.
// In Docker, nginx proxies /api to the api service instead.
export default defineConfig({
  plugins: [react(), {
    name: "visit-offline-shell",
    apply: "build",
    generateBundle(_, bundle) {
      const files = Object.keys(bundle).filter(name => name.startsWith("assets/")).map(name => "/" + name);
      this.emitFile({
        type: "asset",
        fileName: "sw.js",
        source: "const files = " + JSON.stringify(files) + ";\n" + readFileSync("offline-worker.js", "utf8"),
      });
    },
  }],
  server: {
    host: "0.0.0.0",
    port: 5173,
    proxy: {
      "/api": {
        target: process.env.VITE_API_PROXY ?? "http://localhost:8000",
        changeOrigin: true,
      },
    },
  },
});
