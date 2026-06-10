import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const backendUrl =
  process.env.BACKEND_URL || process.env.VITE_BACKEND_URL || "http://localhost:8000";

export default defineConfig({
  envDir: "..",
  plugins: [react()],
  server: {
    port: 8501,
    proxy: {
      "/api": {
        target: backendUrl,
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api/, ""),
      },
    },
  },
  preview: {
    port: 8501,
  },
});
