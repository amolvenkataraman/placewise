// The Node globals the smoke tests and their config read (Playwright runs them in Node); spares the
// workspace a dependency on @types/node.
declare const process: { env: Record<string, string | undefined> };
// and the one module the quick-links test reads its expectations with
declare module "node:fs" {
  export function readFileSync(path: URL | string, encoding: "utf-8"): string;
}
