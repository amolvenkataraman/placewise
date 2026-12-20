import { defineConfig } from "@playwright/test";

// The Sandbox's browser tests. With SANDBOX_URL (e.g. http://127.0.0.1:8771, a `placewise sandbox`
// over real packs and placewise-data's register) it runs against that server as it is. Without it,
// it starts e2e/serve.py: a synthetic pack and the test register, which the page's wasm engine
// reads. start.spec.ts and map.spec.ts start their own over a synthetic release (e2e/release.ts).
const external = process.env.SANDBOX_URL;
const port = 8772;

export default defineConfig({
  testDir: "e2e",
  timeout: 60_000,
  reporter: process.env.CI ? [["github"], ["list"]] : "list",
  use: { baseURL: external ?? `http://127.0.0.1:${port}`, viewport: { width: 1280, height: 800 } },
  webServer: external
    ? undefined
    : {
        command: `uv run python web/sandbox/e2e/serve.py --port ${port}`,
        cwd: "../..",
        url: `http://127.0.0.1:${port}/decisions/index.json`,
        timeout: 120_000,
        reuseExistingServer: false,
      },
});
