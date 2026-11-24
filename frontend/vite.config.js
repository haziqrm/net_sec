// Vite config for the browser demo.
// Dev: `npm run dev` serves on 127.0.0.1:5173 and passes /api to the Python server on 8000.
// Build: `npm run build` writes dist/, which the Python server serves.
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    proxy: { "/api": "http://127.0.0.1:8000" },
  },
  preview: { host: "127.0.0.1", port: 4173, strictPort: true },
  build: { outDir: "dist", emptyOutDir: true },
});
