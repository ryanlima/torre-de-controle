// Worker da torre: lê o estado pelo torre.py e executa as duas ações do painel (ir para a aba, abrir link).
// Sem rede e sem credencial: usa o orca CLI e o Chrome que já estão autenticados na máquina.
import type { OrcaWorkerApi } from 'orca/worker'
import { execFile } from 'node:child_process'
import { readFile } from 'node:fs/promises'
import { homedir } from 'node:os'
import { join } from 'node:path'
import { abaDaTorre, argsChrome, argsConcluir, argsEnviar, argsEstacionar, argsRetomar, argsTrocarAba, handleValido, perfilValido, saidaTorre, taskValida, textoValido, urlPermitida } from './acoes'

const CASA = homedir()
const TORRE_PY = join(CASA, '.claude/skills/torre-de-controle/scripts/torre.py')
const PAINEL_JSON = join(CASA, '.torre/painel.json')
const ORCA = '/Applications/Orca.app/Contents/Resources/bin/orca'
const ENV = { ...process.env, PATH: ['/Applications/Orca.app/Contents/Resources/bin', '/opt/homebrew/bin', '/usr/local/bin', '/usr/bin', '/bin', process.env.PATH].filter(Boolean).join(':') }

function rodar(cmd: string, args: string[], timeout = 20000): Promise<string> {
  return new Promise((resolve, reject) => {
    execFile(cmd, args, { env: ENV, cwd: CASA, timeout }, (erro, stdout, stderr) => {
      if (erro) reject(new Error((stderr || erro.message).toString().slice(0, 300)))
      else resolve(stdout.toString())
    })
  })
}

// torre.py recusa com exit 4/5 e explica no stdout: o painel mostra esse texto.
function rodarTorre(args: string[], timeout = 60000): Promise<{ codigo: number; saida: string }> {
  return new Promise((resolve) => {
    execFile('nice', ['-n', '19', 'python3', ...args], { env: ENV, cwd: CASA, timeout }, (erro, stdout, stderr) => {
      const codigo = erro ? (typeof (erro as { code?: unknown }).code === 'number' ? (erro as { code: number }).code : 1) : 0
      resolve({ codigo, saida: saidaTorre(`${stdout || ''}${codigo && stderr ? `\n${stderr}` : ''}`) })
    })
  })
}

export default function activate(orca: OrcaWorkerApi): void {
  orca.panels.handle('torre.dados', async () => {
    await rodar('nice', ['-n', '19', 'python3', TORRE_PY, 'painel'])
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
      await rodar('/usr/bin/open', argsChrome(perfil, u), 10000)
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
      await rodar('nice', ['-n', '19', 'python3', ...argsConcluir(TORRE_PY, t, dia)])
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
      mensagem = `${tk ? `Sobre o card ${tk}: ` : ''}${txt} (Veio do painel. Responda também por lá: python3 ~/.claude/skills/torre-de-controle/scripts/torre.py conversa --texto "<resposta curta>"${tk ? ` --task ${tk}` : ''})`
    } else {
      alvo = handleValido(handle)
      if (!alvo) return { ok: false, erro: 'A aba deste card foi fechada.' }
    }
    const t = taskValida(task)
    const registro = ['-n', '19', 'python3', TORRE_PY, 'conversa', '--de', 'ryan', '--para', destino === 'torre' ? 'torre' : 'agente', `--texto=${txt}`]
    if (t) registro.push('--task', t)
    await rodar('nice', registro).catch((e) => orca.log(`conversa não gravou: ${(e as Error).message}`))
    try {
      await rodar(ORCA, argsEnviar(alvo, mensagem), 15000)
      return { ok: true }
    } catch (e) {
      orca.log(`torre.enviar falhou: ${(e as Error).message}`)
      return { ok: false, erro: 'A aba não recebeu a mensagem. Ela pode ter sido fechada; atualize o radar.' }
    }
  })
}
