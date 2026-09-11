import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  // This app ships no PostCSS pipeline (antd styles come from CSS-in-JS).
  // Declaring an empty inline config stops Vite from walking up parent
  // directories and picking up unrelated postcss.config.* files.
  css: { postcss: { plugins: [] } },
  server: {
    port: 5173,
    proxy: {
      "/api": { target: "http://localhost:8000", changeOrigin: true },
      "/healthz": { target: "http://localhost:8000", changeOrigin: true },
    },
  },
});
