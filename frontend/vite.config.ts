import { defineConfig } from "vite";

const vitePort = Number(process.env.VITE_PORT || 5174);
const djangoOrigin = `http://127.0.0.1:${process.env.DJANGO_PORT || "8002"}`;
// Preserve the browser Host so Django compares the same-origin Host and Origin.
// Vite's string shorthand changes Host to the backend target.
const djangoProxy = { target: djangoOrigin, changeOrigin: false };

export default defineConfig({
  server: {
    host: "127.0.0.1",
    port: vitePort,
    strictPort: true,
    proxy: {
      "/api": djangoProxy,
      "/admin": djangoProxy,
      "/static": djangoProxy,
      "/item-images": djangoProxy,
    },
  },
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (id.includes("node_modules/react-dom") || id.includes("node_modules/react-router")) {
            return "vendor-react";
          }
          if (id.includes("/src/i18n/locales/")) {
            return "i18n-locales";
          }
          if (id.includes("/src/features/staff/")) {
            return "staff-workspace";
          }
        },
      },
    },
  },
});
