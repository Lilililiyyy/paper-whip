import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  base: "/desktop/",
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    proxy: { "/api": { target: process.env.PAPER_WHIP_DEV_BACKEND ?? "http://127.0.0.1:8765", ws: true } },
  },
});
