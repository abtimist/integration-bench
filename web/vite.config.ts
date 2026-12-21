import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
export default defineConfig({
  plugins: [react()],
  // Keep even small font subsets on the same origin under the page resource policy.
  build: { assetsInlineLimit: 0 },
  server: {
    proxy: {
      // Preserve the browser-facing host for FastAPI's write origin check.
      "/api": { target: "http://127.0.0.1:8000", changeOrigin: false },
    },
  },
});
