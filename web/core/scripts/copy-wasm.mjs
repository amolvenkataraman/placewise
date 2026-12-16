// Copies the generated wasm module and its glue (src/wasm/, made by build-wasm.sh) beside the
// compiled TypeScript in dist/, where dist/index.js imports them.
import { copyFileSync, existsSync, mkdirSync, readdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(dirname(fileURLToPath(import.meta.url)));
const from = join(here, "src", "wasm");
const to = join(here, "dist", "wasm");
if (!existsSync(join(from, "placewise_wasm_bg.wasm"))) {
  console.error("src/wasm/ is missing: run `pnpm build:wasm` first (scripts/build-wasm.sh)");
  process.exit(1);
}
mkdirSync(to, { recursive: true });
for (const name of readdirSync(from)) {
  if (/\.(js|d\.ts|wasm)$/.test(name)) copyFileSync(join(from, name), join(to, name));
}
