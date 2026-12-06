import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// En développement, les appels /api et /widget.js sont redirigés vers le back-end FastAPI.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": "http://localhost:8000",
      "/widget.js": "http://localhost:8000",
    },
  },
  build: { chunkSizeWarningLimit: 4000 },
});
