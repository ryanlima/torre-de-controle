// Só o pedaço do Node que o worker usa; evita instalar @types/node.
declare module 'node:child_process' {
  export function execFile(file: string, args: string[], options: { env?: Record<string, string | undefined>; cwd?: string; timeout?: number },
    callback: (error: Error | null, stdout: string, stderr: string) => void): unknown
}
declare module 'node:fs/promises' { export function readFile(path: string, encoding: 'utf-8'): Promise<string> }
declare module 'node:os' { export function homedir(): string }
declare module 'node:path' { export function join(...parts: string[]): string }
declare const process: { env: Record<string, string | undefined> }
