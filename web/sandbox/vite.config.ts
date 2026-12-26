import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The build lands in the Python package, which ships it in the wheel and serves it with
// `placewise sandbox`. In `pnpm dev`, the server's own paths go to a running `placewise sandbox`.
// `vite build --mode static` (`pnpm build:static`) is the public build, with no server behind it, in
// dist/static/ (docs/deploy-cloudflare.md).
const sandbox = "http://127.0.0.1:8771";

export default defineConfig(({ mode }) => ({
  base: "./",
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": new URL("./src", import.meta.url).pathname } },
  build: {
    outDir: mode === "static" ? "dist/static" : "../../src/placewise/service/sandbox/web",
    emptyOutDir: true,
    chunkSizeWarningLimit: 1500, // MapLibre GL JS alone is ~1 MB minified
  },
  server: {
    host: "127.0.0.1",
    proxy: {
      "/v1": sandbox,
      "/packs": sandbox,
      "/decisions": sandbox,
      "/coverage": sandbox,
      // the server takes a POST only from its own page
      "/sandbox": { target: sandbox, changeOrigin: true, headers: { origin: sandbox } },
    },
  },
}));
