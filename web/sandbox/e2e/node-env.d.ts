// The Node globals and modules the browser tests and their config use (Playwright runs them in
// Node); spares the workspace a dependency on @types/node.
declare const process: { env: Record<string, string | undefined> };
declare class Buffer extends Uint8Array {
  static from(text: string, encoding: "base64"): Buffer;
}
declare module "node:fs" {
  export function readFileSync(path: URL | string, encoding: "utf-8"): string;
  export function writeFileSync(path: string, text: string): void;
  export function mkdtempSync(prefix: string): string;
  export function rmSync(path: string, options?: { recursive?: boolean; force?: boolean }): void;
}
declare module "node:os" {
  export function tmpdir(): string;
}
declare module "node:net" {
  interface Server {
    listen(port: number, host: string, then: () => void): void;
    address(): { port: number };
    close(then?: () => void): void;
  }
  export function createServer(): Server;
}
declare module "node:child_process" {
  interface Output {
    on(event: "data", then: (chunk: { toString(): string }) => void): void;
  }
  interface Child {
    stdout: Output;
    stderr: Output;
    kill(signal?: string): boolean;
    on(event: "exit", then: (code: number | null) => void): void;
  }
  export function spawn(command: string, args: string[], options: { cwd: URL }): Child;
}
