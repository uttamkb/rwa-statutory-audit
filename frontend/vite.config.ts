import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

export default defineConfig({
  base: "./",
  plugins: [react()],
  test: {
    exclude: ["e2e/**", "e2e-real/**", "node_modules/**"],
  },
  build: {
    outDir: "dist",
    emptyOutDir: true,
  },
});
