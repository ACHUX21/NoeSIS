import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The build is served by the FastAPI backend (noesis.web), so it is emitted
// straight into the Python package.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  build: {
    outDir: "../src/noesis/static",
    emptyOutDir: true,
  },
  server: {
    // `npm run dev` talks to a locally running backend.
    proxy: {
      "/api": "http://127.0.0.1:8000",
    },
  },
});
