import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Im Entwicklungsmodus /api an ein laufendes Backend weiterreichen
// (Standard: localhost:8000, änderbar mit CALLBOX_API=http://<pi>:8000).
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: { "/api": process.env.CALLBOX_API || "http://localhost:8000" },
  },
});
