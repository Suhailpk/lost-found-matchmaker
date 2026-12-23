declare const process: {
  env: Record<string, string | undefined>;
  cwd(): string;
};

declare module "node:fs" {
  export function existsSync(path: string): boolean;
  export function readFileSync(path: string, encoding: "utf-8"): string;
  export function readdirSync(path: string): string[];
  export function statSync(path: string): { mtimeMs: number };
}

declare module "node:path" {
  const path: {
    resolve(...paths: string[]): string;
    join(...paths: string[]): string;
  };
  export default path;
}

declare module "node:child_process" {
  export function execFileSync(
    file: string,
    args?: readonly string[],
    options?: { env?: Record<string, string | undefined>; stdio?: string; timeout?: number },
  ): string;
}
