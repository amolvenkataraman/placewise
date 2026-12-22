// A Sandbox of its own over e2e/serve.py's synthetic release, for the tests of what is fetched and
// when: each has an empty cache and a server nobody has pressed start on.
import { spawn } from "node:child_process";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";

import { type Page, test as base, expect } from "@playwright/test";

export interface Sandbox {
  url: string;
  /** what `placewise sandbox` printed */
  printed(): string;
  /** Make a pack's download wait, or fail, until `free`. */
  hold(pack: string): void;
  break(pack: string): void;
  free(pack: string): void;
  stop(): Promise<void>;
}

export async function startSandbox(port = 0): Promise<Sandbox> {
  const folder = mkdtempSync(`${tmpdir()}/placewise-e2e-`);
  const args = ["run", "python", "web/sandbox/e2e/serve.py", "--release", folder, "--port", String(port)];
  const child = spawn("uv", args, { cwd: new URL("../../../", import.meta.url) });
  let out = "";
  const gone = new Promise<void>((resolve) => child.on("exit", () => resolve()));
  const url = await new Promise<string>((resolve, reject) => {
    const read = (chunk: { toString(): string }) => {
      out += chunk.toString();
      // the line after the address says what happens next: the whole message is there
      const found = /placewise sandbox: (http:\S+?)\/ [^]*Nothing is downloaded/.exec(out);
      if (found) resolve(found[1]);
    };
    child.stdout.on("data", read);
    child.stderr.on("data", read);
    void gone.then(() => reject(new Error(`the Sandbox stopped:\n${out}`)));
  });
  return {
    url,
    printed: () => out,
    hold: (pack) => writeFileSync(`${folder}/hold-${pack}`, ""),
    break: (pack) => writeFileSync(`${folder}/break-${pack}`, ""),
    free: (pack) => {
      for (const what of ["hold", "break"]) rmSync(`${folder}/${what}-${pack}`, { force: true });
    },
    async stop() {
      child.kill("SIGINT");
      await gone;
      rmSync(folder, { recursive: true, force: true });
    },
  };
}

export const test = base.extend<{ sandbox: Sandbox }>({
  sandbox: async ({}, use) => {
    const sandbox = await startSandbox();
    await use(sandbox);
    await sandbox.stop();
  },
});

/** The packs the engine answers from now; none while the page is still starting (just after a reload). */
export const openPacks = (page: Page) =>
  page.evaluate(() => (window as unknown as { __sandbox?: { open: string[] } }).__sandbox?.open ?? []);

/** Opens `hash`, agrees if asked, and waits for the base packs. */
export async function enter(page: Page, sandbox: Sandbox, hash = "") {
  await page.goto(`${sandbox.url}/${hash}`);
  await page.locator("#start").click();
  await expect.poll(() => openPacks(page), { timeout: 30_000 }).toEqual(expect.arrayContaining(["world", "world-admin", "world-water"]));
}
