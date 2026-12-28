import { assert, mockHost, mountWorker, test } from 'orca/testing'
import { argsChrome, argsChromeWindows, argsTrocarAba, comandoPython, handleValido, perfilValido, urlPermitida } from './acoes'
import * as main from './worker'

test('só abre https do GitHub e do ClickUp', () => {
  assert.equal(urlPermitida('https://github.com/exemplo/app/pull/42'), 'https://github.com/exemplo/app/pull/42')
  assert.equal(urlPermitida('https://app.clickup.com/t/abc123'), 'https://app.clickup.com/t/abc123')
  assert.equal(urlPermitida('http://github.com/x'), null)
  assert.equal(urlPermitida('https://github.com.evil.io/x'), null)
  assert.equal(urlPermitida('file:///etc/passwd'), null)
  assert.equal(urlPermitida('javascript:alert(1)'), null)
  assert.equal(urlPermitida(42), null)
})

test('perfil do Chrome só aceita pasta de perfil', () => {
  assert.equal(perfilValido('Profile 2'), 'Profile 2')
  assert.equal(perfilValido('Default'), 'Default')
  assert.equal(perfilValido('Profile 2 --remote-debugging-port=1'), null)
  assert.equal(perfilValido(''), null)
})

test('monta os argumentos do open e do orca', () => {
  assert.deepEqual(argsChrome('Profile 2', 'https://github.com/x'),
    ['-na', 'Google Chrome', '--args', '--profile-directory=Profile 2', 'https://github.com/x'])
  assert.deepEqual(argsTrocarAba('term_00000000-0000-4000-8000-000000000001'),
    ['terminal', 'switch', '--terminal', 'term_00000000-0000-4000-8000-000000000001', '--json'])
})

test('no Windows chama python e chrome.exe direto', () => {
  assert.deepEqual(comandoPython(true, ['t.py', 'painel']), ['python', ['t.py', 'painel']])
  assert.deepEqual(comandoPython(false, ['t.py', 'painel']), ['nice', ['-n', '19', 'python3', 't.py', 'painel']])
  assert.deepEqual(argsChromeWindows('Default', 'https://github.com/x?a=1&b=2'), ['--profile-directory=Default', 'https://github.com/x?a=1&b=2'])
})

test('handle de terminal com formato do Orca', () => {
  assert.equal(handleValido('term_00000000-0000-4000-8000-000000000001'), 'term_00000000-0000-4000-8000-000000000001')
  assert.equal(handleValido('term_x; rm -rf ~'), null)
  assert.equal(handleValido(''), null)
})

test('o worker recusa link e aba inválidos sem rodar nada', async () => {
  const worker = await mountWorker(main, { host: mockHost({ settings: { perfilChrome: 'Profile 2' } }) })
  assert.deepEqual(await worker.request('torre.abrir', { url: 'https://evil.io/x' }), { ok: false, erro: 'Só abro links https do GitHub e do ClickUp.' })
  assert.deepEqual(await worker.request('torre.aba', { handle: 'nada' }), { ok: false, erro: 'Esta aba não existe mais no Orca.' })
  await worker.deactivate()
})

import { abaDaTorre, argsConcluir, argsEnviar, argsEstacionar, argsRetomar, saidaTorre, taskValida, textoValido } from './acoes'

test('valida task e texto', () => {
  assert.equal(taskValida('PROJ-6173'), 'PROJ-6173')
  assert.equal(taskValida('DESENCOSTA-1.1.0'), 'DESENCOSTA-1.1.0')
  assert.equal(taskValida('../etc'), null)
  assert.equal(taskValida('a/../b'), null)
  assert.equal(textoValido('  concluída, PR mergeado \n'), 'concluída, PR mergeado')
  assert.equal(textoValido('a\u001b[2Jb'), 'a[2Jb')
  assert.equal(textoValido('   '), null)
  assert.equal(textoValido('x'.repeat(2001)), null)
})

test('monta envio, conclusão e acha a aba da torre', () => {
  assert.deepEqual(argsEnviar('term_abcdefgh', 'oi'), ['terminal', 'send', '--terminal', 'term_abcdefgh', '--text', 'oi', '--enter', '--json'])
  assert.deepEqual(argsConcluir('/t.py', 'PROJ-6173', '15/12').slice(1, 6), ['atualizar', '--task', 'PROJ-6173', '--estado', 'concluido'])
  assert.equal(abaDaTorre([{ nome: 'Estudo: torre visual', handle: 'term_aaaaaaaa' }, { nome: 'Torre de controle', handle: 'term_bbbbbbbb' }]), 'term_bbbbbbbb')
  assert.equal(abaDaTorre([]), null)
})

test('estacionar e retomar sempre com --aplicar e a task validada', () => {
  assert.deepEqual(argsEstacionar('/t.py', 'PROJ-5388'), ['/t.py', 'estacionar', '--task', 'PROJ-5388', '--aplicar'])
  assert.deepEqual(argsRetomar('/t.py', 'PROJ-5388'), ['/t.py', 'retomar', '--task', 'PROJ-5388', '--aplicar'])
  assert.equal(saidaTorre('\n  Recusado: trabalhando  \n'), 'Recusado: trabalhando')
  assert.equal(saidaTorre('x'.repeat(2000)).length, 1200)
  assert.equal(saidaTorre(undefined), '')
})

test('o worker recusa estacionar e retomar com task inválida sem rodar nada', async () => {
  const worker = await mountWorker(main, { host: mockHost({ settings: {} }) })
  assert.deepEqual(await worker.request('torre.estacionar', { task: '../x; rm' }), { ok: false, erro: 'Card inválido.' })
  assert.deepEqual(await worker.request('torre.retomar', { task: '' }), { ok: false, erro: 'Card inválido.' })
  await worker.deactivate()
})
