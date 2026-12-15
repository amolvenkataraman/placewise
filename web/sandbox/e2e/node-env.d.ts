// The one Node global the smoke test and its config read (Playwright runs them in Node); spares the
// workspace a dependency on @types/node.
declare const process: { env: Record<string, string | undefined> };
