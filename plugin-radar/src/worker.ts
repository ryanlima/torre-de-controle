// Worker da torre: lê o estado pelo torre.py e executa as duas ações do painel (ir para a aba, abrir link).
// Sem rede e sem credencial: usa o orca CLI e o Chrome que já estão autenticados na máquina.
import type { OrcaWorkerApi } from 'orca/worker'
import { execFile, spawn } from 'node:child_process'
import { access, readFile } from 'node:fs/promises'
import { homedir } from 'node:os'
import { join } from 'node:path'
import { abaDaTorre, argsChrome, argsChromeWindows, argsConcluir, argsEnviar, argsEstacionar, argsRetomar, argsTrocarAba, comandoPython, handleValido, perfilValido, saidaTorre, taskValida, textoValido, urlPermitida } from './acoes'

const CASA = homedir()
const WINDOWS = process.platform === 'win32'
const LOCAL = process.env.LOCALAPPDATA ?? join(CASA, 'AppData/Local')
const TORRE_PY = join(CASA, '.claude/skills/torre-de-controle/scripts/torre.py')
const PAINEL_JSON = join(CASA, '.torre/painel.json')
const ORCA = WINDOWS ? join(LOCAL, 'Programs/orca/resources/bin/orca.exe') : '/Applications/Orca.app/Contents/Resources/bin/orca'
// No Windows a variável é `Path`, e o torre.py acha o orca por ela: só o Mac precisa montar o PATH.
const ENV = WINDOWS ? { ...process.env } : { ...process.env, PATH: ['/Applications/Orca.app/Contents/Resources/bin', '/opt/homebrew/bin', '/usr/local/bin', '/usr/bin', '/bin', process.env.PATH].filter(Boolean).join(':') }

function rodar(cmd: string, args: string[], timeout = 20000): Promise<string> {
  return new Promise((resolve, reject) => {
    execFile(cmd, args, { env: ENV, cwd: CASA, timeout, windowsHide: true }, (erro, stdout, stderr) => {
      if (erro) reject(new Error((stderr || erro.message).toString().slice(0, 300)))
      else resolve(stdout.toString())
    })
  })
}

// torre.py recusa com exit 4/5 e explica no stdout: o painel mostra esse texto.
function rodarTorre(args: string[], timeout = 60000): Promise<{ codigo: number; saida: string }> {
  return new Promise((resolve) => {
    const [cmd, argv] = comandoPython(WINDOWS, args)
    execFile(cmd, argv, { env: ENV, cwd: CASA, timeout, windowsHide: true }, (erro, stdout, stderr) => {
      const codigo = erro ? (typeof (erro as unknown as { code?: unknown }).code === 'number' ? (erro as unknown as { code: number }).code : 1) : 0
      resolve({ codigo, saida: saidaTorre(`${stdout || ''}${codigo && stderr ? `\n${stderr}` : ''}`) })
    })
  })
}

/** Chrome no Windows: solto do worker, porque sem Chrome aberto este processo vira o próprio navegador. */
async function abrirChromeWindows(perfil: string, url: string): Promise<void> {
  const dados = join(LOCAL, 'Google/Chrome/User Data')
  // Perfil inexistente faria o Chrome criar um novo.
  const pasta = await access(join(dados, perfil)).then(() => perfil, () => 'Default')
  const bases = [process.env.ProgramFiles, process.env['ProgramFiles(x86)'], LOCAL]
  for (const base of bases) {
    if (!base) continue
    const exe = join(base, 'Google/Chrome/Application/chrome.exe')
    if (!(await access(exe).then(() => true, () => false))) continue
    return new Promise((resolve, reject) => {
      const p = spawn(exe, argsChromeWindows(pasta, url), { detached: true, stdio: 'ignore' })
      p.once('error', reject)
      p.once('spawn', () => { p.unref(); resolve() })
    })
  }
  throw new Error('chrome.exe não encontrado')
}

export default function activate(orca: OrcaWorkerApi): void {
  orca.panels.handle('torre.dados', async () => {
    await rodar(...comandoPython(WINDOWS, [TORRE_PY, 'painel']))
    return JSON.parse(await readFile(PAINEL_JSON, 'utf-8'))
  })

  orca.panels.handle('torre.aba', async ({ handle }) => {
    const h = handleValido(handle)
    if (!h) return { ok: false, erro: 'Esta aba não existe mais no Orca.' }
    try {
      await rodar(ORCA, argsTrocarAba(h), 10000)
      return { ok: true }
    } catch (e) {
      orca.log(`torre.aba falhou: ${(e as Error).message}`)
      return { ok: false, erro: 'O Orca não achou a aba. Ela pode ter sido fechada; atualize o radar.' }
    }
  })

  orca.panels.handle('torre.abrir', async ({ url }) => {
    const u = urlPermitida(url)
    if (!u) return { ok: false, erro: 'Só abro links https do GitHub e do ClickUp.' }
    const perfil = perfilValido(await orca.settings.get('perfilChrome')) ?? 'Profile 2'
    try {
      if (WINDOWS) await abrirChromeWindows(perfil, u)
      else await rodar('/usr/bin/open', argsChrome(perfil, u), 10000)
      return { ok: true }
    } catch (e) {
      orca.log(`torre.abrir falhou: ${(e as Error).message}`)
      return { ok: false, erro: 'O Chrome não abriu. Confira o perfil nas configurações do plugin.' }
    }
  })

  orca.panels.handle('torre.concluir', async ({ task }) => {
    const t = taskValida(task)
    if (!t) return { ok: false, erro: 'Card inválido.' }
    const hoje = new Date()
    const dia = `${String(hoje.getDate()).padStart(2, '0')}/${String(hoje.getMonth() + 1).padStart(2, '0')}`
    try {
      await rodar(...comandoPython(WINDOWS, argsConcluir(TORRE_PY, t, dia)))
      return { ok: true }
    } catch (e) {
      orca.log(`torre.concluir falhou: ${(e as Error).message}`)
      return { ok: false, erro: `Não consegui concluir ${t}: ${(e as Error).message}` }
    }
  })

  for (const [nome, montar] of [['torre.estacionar', argsEstacionar], ['torre.retomar', argsRetomar]] as const) {
    orca.panels.handle(nome, async ({ task }) => {
      const t = taskValida(task)
      if (!t) return { ok: false, erro: 'Card inválido.' }
      const { codigo, saida } = await rodarTorre(montar(TORRE_PY, t))
      if (codigo !== 0) orca.log(`${nome} ${t} saiu com ${codigo}`)
      return codigo === 0 ? { ok: true, saida } : { ok: false, erro: saida || `torre.py saiu com ${codigo}` }
    })
  }

  orca.panels.handle('torre.enviar', async ({ destino, handle, task, texto }) => {
    const txt = textoValido(texto)
    if (!txt) return { ok: false, erro: 'Escreva uma mensagem de até 2000 caracteres.' }
    let alvo: string | null
    let mensagem = txt
    if (destino === 'torre') {
      alvo = abaDaTorre(JSON.parse(await readFile(PAINEL_JSON, 'utf-8')).abas)
      if (!alvo) return { ok: false, erro: 'Não achei a aba "Torre de controle" aberta no Orca.' }
      const tk = taskValida(task)
      mensagem = `${tk ? `Sobre o card ${tk}: ` : ''}${txt} (Veio do painel. Responda também por lá: ${WINDOWS ? 'python' : 'python3'} ~/.claude/skills/torre-de-controle/scripts/torre.py conversa --texto "<resposta curta>"${tk ? ` --task ${tk}` : ''})`
    } else {
      alvo = handleValido(handle)
      if (!alvo) return { ok: false, erro: 'A aba deste card foi fechada.' }
    }
    const t = taskValida(task)
    const registro = [TORRE_PY, 'conversa', '--de', 'ryan', '--para', destino === 'torre' ? 'torre' : 'agente', `--texto=${txt}`]
    if (t) registro.push('--task', t)
    await rodar(...comandoPython(WINDOWS, registro)).catch((e) => orca.log(`conversa não gravou: ${(e as Error).message}`))
    try {
      await rodar(ORCA, argsEnviar(alvo, mensagem), 15000)
      return { ok: true }
    } catch (e) {
      orca.log(`torre.enviar falhou: ${(e as Error).message}`)
      return { ok: false, erro: 'A aba não recebeu a mensagem. Ela pode ter sido fechada; atualize o radar.' }
    }
  })
}
