// Regras puras das ações do painel: o que pode ser aberto e com quais argumentos. Testadas em acoes.test.ts.

/** Hosts que o painel abre no Chrome da empresa. Qualquer outro link é recusado. */
export const HOSTS_PERMITIDOS = ['github.com', 'app.clickup.com']

export function urlPermitida(url: unknown): string | null {
  if (typeof url !== 'string') return null
  let u: URL
  try {
    u = new URL(url)
  } catch {
    return null
  }
  if (u.protocol !== 'https:' || !HOSTS_PERMITIDOS.includes(u.hostname)) return null
  return u.toString()
}

/** Pasta de perfil do Chrome: "Default" ou "Profile N". Evita que a configuração vire argumento arbitrário. */
export function perfilValido(perfil: unknown): string | null {
  return typeof perfil === 'string' && /^(Default|Profile \d{1,3})$/.test(perfil) ? perfil : null
}

export function argsChrome(perfil: string, url: string): string[] {
  return ['-na', 'Google Chrome', '--args', `--profile-directory=${perfil}`, url]
}

/** No Windows o chrome.exe recebe os argumentos direto, sem o `open`. */
export function argsChromeWindows(perfil: string, url: string): string[] {
  return [`--profile-directory=${perfil}`, url]
}

/** Comando que roda o torre.py. No Windows não há `nice`, e `python3` costuma ser só o atalho da Store. */
export function comandoPython(windows: boolean, args: string[]): [string, string[]] {
  return windows ? ['python', args] : ['nice', ['-n', '19', 'python3', ...args]]
}

/** Handle de terminal do Orca, como `orca terminal list` devolve. */
export function handleValido(handle: unknown): string | null {
  return typeof handle === 'string' && /^term_[A-Za-z0-9-]{8,64}$/.test(handle) ? handle : null
}

export function argsTrocarAba(handle: string): string[] {
  return ['terminal', 'switch', '--terminal', handle, '--json']
}

/** Id de card da torre (nome do arquivo em ~/.torre/agentes). */
export function taskValida(task: unknown): string | null {
  return typeof task === 'string' && /^[A-Za-z0-9][A-Za-z0-9.-]{1,60}$/.test(task) ? task : null
}

/** Texto que o painel manda para uma aba: sem vazio, até 2000 caracteres, sem bytes de controle. */
export function textoValido(texto: unknown): string | null {
  if (typeof texto !== 'string') return null
  const t = texto.replace(/[\u0000-\u0008\u000b-\u001f\u007f]/g, '').trim()
  return t && t.length <= 2000 ? t : null
}

export function argsEnviar(handle: string, texto: string): string[] {
  return ['terminal', 'send', '--terminal', handle, '--text', texto, '--enter', '--json']
}

export function argsConcluir(torrePy: string, task: string, dia: string): string[] {
  return [torrePy, 'atualizar', '--task', task, '--estado', 'concluido', '--ultimo', `Concluído pelo painel em ${dia}`]
}

export function argsEstacionar(torrePy: string, task: string): string[] {
  return [torrePy, 'estacionar', '--task', task, '--aplicar']
}

export function argsRetomar(torrePy: string, task: string): string[] {
  return [torrePy, 'retomar', '--task', task, '--aplicar']
}

/** Saída do torre.py para mostrar no painel: sem linhas vazias nas pontas, até 1200 caracteres. */
export function saidaTorre(texto: unknown): string {
  return typeof texto === 'string' ? texto.trim().slice(0, 1200) : ''
}

/** Aba do agente orquestrador: a que se chama "Torre de controle". */
export function abaDaTorre(abas: unknown): string | null {
  if (!Array.isArray(abas)) return null
  const a = abas.find((x) => x && typeof x.nome === 'string' && x.nome.trim().toLowerCase() === 'torre de controle')
  return a ? handleValido(a.handle) : null
}
