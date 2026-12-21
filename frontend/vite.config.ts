import { defineConfig } from "vite";

const vitePort = Number(process.env.VITE_PORT || 5174);
const djangoOrigin = `http://127.0.0.1:${process.env.DJANGO_PORT || "8002"}`;

export default defineConfig({
  server: {
    host: "127.0.0.1",
    port: vitePort,
    strictPort: true,
    proxy: {
      "/api": djangoOrigin,
      "/admin": djangoOrigin,
      "/static": djangoOrigin,
      "/item-images": djangoOrigin,
    },
  },
});
