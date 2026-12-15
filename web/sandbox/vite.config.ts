import { defineConfig } from "vite";

// The build lands in the Python package, which ships it in the wheel and serves it with
// `placewise sandbox`. In `pnpm dev`, /v1, /packs and /spike go to a running `placewise sandbox`.
const sandbox = "http://127.0.0.1:8771";

export default defineConfig({
  base: "./",
  build: {
    outDir: "../../src/placewise/service/sandbox/web",
    emptyOutDir: true,
    chunkSizeWarningLimit: 1500, // MapLibre GL JS alone is ~1 MB minified
  },
  server: {
    host: "127.0.0.1",
    proxy: { "/v1": sandbox, "/packs": sandbox, "/spike": sandbox },
  },
});
