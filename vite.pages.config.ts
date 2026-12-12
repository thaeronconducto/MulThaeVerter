import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
export default defineConfig({
  root: "pages",
  base: "./",
  publicDir: "../web/public",
  plugins: [react()],
  worker: { format: "es" },
  build: { outDir: "../dist-pages", emptyOutDir: true },
});
