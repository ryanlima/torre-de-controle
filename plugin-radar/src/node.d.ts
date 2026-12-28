// Só o pedaço do Node que o worker usa; evita instalar @types/node.
declare module 'node:child_process' {
  export function spawn(file: string, args: string[], options: { detached?: boolean; stdio?: 'ignore' }):
    { once(evento: 'spawn' | 'error', f: (e: Error) => void): void; unref(): void }
  export function execFile(file: string, args: string[], options: { env?: Record<string, string | undefined>; cwd?: string; timeout?: number; windowsHide?: boolean },
    callback: (error: Error | null, stdout: string, stderr: string) => void): unknown
}
declare module 'node:fs/promises' { export function readFile(path: string, encoding: 'utf-8'): Promise<string>; export function access(path: string): Promise<void> }
declare module 'node:os' { export function homedir(): string }
declare module 'node:path' { export function join(...parts: string[]): string }
declare const process: { env: Record<string, string | undefined>; platform: string }
