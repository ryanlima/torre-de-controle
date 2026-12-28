---
name: torre-de-controle
description: Orquestração pessoal dos agentes do Ryan no Orca - status por agente em ~/.torre/agentes, fila "precisa de mim", foco do dia, daily, weekly, handoff de fim de dia e resumo de thread do Slack, com limite de WIP. Use when /manha, /varredura, /daily, /weekly, /fim-do-dia, /thread, ou quando pedirem "status de todos os agentes", "o que cada agente está fazendo", "o que precisa de mim", "atualiza pra daily", "puxe o que andou hoje", "monta a weekly", "registra esta task na torre" ou ao assumir uma task numa sessão nova. Do NOT use for acompanhar entrega em produção (acompanhamento-prod), regressivo da release (regressivo) nem para operar worktrees e terminais do Orca (orca-cli).
license: CC-BY-4.0
metadata:
  author: Ryan Lima
  version: 1.3.0
---

# Torre de controle

O gargalo do Ryan é atenção, não execução. Esta skill transforma o estado dos agentes em filas curtas e rascunhos prontos. Tudo é leitura e rascunho.

## Regras que valem para todo comando
- **Nunca** enviar mensagem no Slack nem mudar task no ClickUp sem o Ryan confirmar explicitamente naquela mensagem. Mudança proposta sai como lista "posso mover X para Y?".
- Nenhuma credencial no código ou nos arquivos da torre. `gh`, `orca` e os conectores usam a autenticação que já existe.
- Saída curta e no formato fixo de `references/formatos.md` (leia antes de responder qualquer comando). `/varredura` com mais de ~15 linhas está errada.
- Mensagem de Slack: leia `voz.md` antes de escrever.
- Prioridade e WIP: `regras.md` (o Ryan edita; leia a cada uso, não memorize).
- Nada em background. Os dados vêm de uma chamada do script na hora.

## Fonte de verdade
1. **Orca** (`orca worktree ps --json`): agentes vivos, estado mecânico (working/done), último prompt e última resposta, PR vinculado e checks. Vários agentes dividem o mesmo checkout, então o Orca é por aba (pane), não por worktree.
2. **Status por agente** em `~/.torre/agentes/<TASK>.md`: o que o Orca não sabe. Campos, uma linha cada: `task`, `link`, `titulo`, `tipo` (codigo|pesquisa), `estado`, `branch`, `pane`, `ultimo_passo`, `proximo_passo`, `bloqueio`, `espera_de` (de quem eu espero, nomes separados por vírgula), `bloqueia` (quem do time espera por isso), `estado_desde` (quando o estado mudou; dá a idade da decisão), `atualizado_em`. Mudança de estado vai para `~/.torre/historico/AAAA-MM-DD.jsonl`.
3. Estados (o script recusa outro valor): `rodando` | `travado` | `precisa-de-mim` | `aguardando` (esperando terceiro) | `pronto-pra-review` | `pausado` | `concluido`. Tipos: `codigo` | `pesquisa`.
4. Complementos sob demanda: ClickUp (conector claude.ai, assignee do Ryan), `gh` (PRs e reviews), `git log`, memória do projeto e, para a missão, o arquivo de progresso indicado em `progresso_missao` no `~/.torre/config.json` (se houver).

Script único (só stdlib): `python3 ~/.claude/skills/torre-de-controle/scripts/torre.py <subcomando>` (no Windows, `python` no lugar de `python3`)
- `varredura`: a fila pronta, já ordenada e cortada.
- `coletar [--git-desde "2026-11-13 00:00"] [--prs]`: JSON com itens (status + Orca), agentes `sem_status`, WIP, commits e PRs.
- `registrar --task PROJ-123 --titulo "..." --tipo codigo --link URL --branch B [--trocar|--junto]`: cria ou atualiza o status ligado ao pane desta sessão (usa `ORCA_PANE_KEY`). Se a aba já tem outro card ativo, recusa (exit 3) até vir `--trocar` (pausa o anterior) ou `--junto`. Avisa se estourou o WIP.
- `atualizar --task T [--estado E] [--ultimo X] [--proximo X] [--bloqueio X] [--espera-de NOME] [--bloqueia X]`: único jeito de mudar um card. Valida estado e tipo (exit 2 se inválido), grava `estado_desde` e o histórico do dia.
- `wip`: WIP (rodando/travado) e processos `claude` vivos contra `regras.md`, a fila de decisões e quem estacionar (exit 1 se estourado).
- `migrar [--aplicar]`: normaliza estado e tipo dos cards antigos e chuta `espera_de` pelo bloqueio. Sem `--aplicar` é só prévia.
- `arquivar [--aplicar] [--dias 2]`: move concluídos para `agentes/arquivo/`.
- `estacionar --task T [--sessao ID] [--aplicar]`: fecha o terminal de um agente parado e grava `sessao`, `cwd`, `estacionado_em` no card; o card fica na fila com 🅿. Sem `sessao` no card, lê a do processo `claude` da aba (`~/.claude/sessions/<pid>.json`). Recusa agente `working`, aba sem sessão achada e a própria aba. Sem `--aplicar` é prévia.
- `retomar --task T [--aplicar]`: abre aba nova com `claude --resume <sessao>` no `cwd` do card e grava o pane novo. Se o cwd sumiu, mostra o `git worktree add` da branch (ver `~/.torre/prs-sem-worktree.md`). Sem `--aplicar` é prévia.
- `painel [--abrir]`: grava `~/.torre/painel.json` e `painel.html` (cards ativos, idade, aguardando por pessoa, abas com botão que copia `orca terminal switch`, histórico do dia, automações). `--abrir` abre ou recarrega numa aba do navegador do Orca.

## Como agente de task (dentro de qualquer sessão)
- Ao assumir uma task: rode `registrar`. Se avisar WIP estourado, diga ao Ryan e sugira o que pausar antes de continuar.
- Ao fim de etapa (commit, PR, bloqueio, pergunta ao Ryan): `torre.py atualizar --task <TASK> --estado ... --ultimo ... --proximo ... --bloqueio ...`. Não edite o card à mão. Frases curtas, sem markdown.
- Esperando outra pessoa: `--estado aguardando --espera-de "Fulana"`.
- Assunto novo nesta aba: `registrar` da task nova com `--trocar`, antes de começar.
- Não publique em base de conhecimento compartilhada enquanto o card não estiver `concluido` (ver `regras.md`).
- Quando parar esperando o Ryan, use `precisa-de-mim` e escreva em `bloqueio` exatamente o que ele precisa decidir ou fazer.
- O Stop hook (`scripts/stop-hook.sh`) grava `sessao` e `cwd` no card da aba (é o que o `retomar` usa) e cobra a atualização uma vez quando algum card ativo da aba passa de 20 min (`TORRE_STALE_MIN`), listando todos. Sessão sem status registrado não é cobrada.

## Painel Torre no Orca
O plugin em `~/.torre/plugin-radar` mostra o radar, o feed "O que mudou" e a conversa com a torre. Mensagem que chega terminando em "(Veio do painel...)" foi escrita pelo Ryan no painel: além de responder na aba, responda curto com `torre.py conversa --texto "..." [--task <TASK>]`, que é o que aparece para ele lá.

## Comandos (na torre)

### /varredura
1. Rode `torre.py varredura` e mostre a saída. Depois rode `torre.py painel` (grava a página; `--abrir` só se o Ryan pedir para ver).
2. Acrescente "Agora:" com a ação nº 1. Se o WIP estourou, "Pausar:" conforme `regras.md`. Se veio a linha 🅿 de agentes vivos acima do teto, "Estacionar:" com os nomes dela (o Ryan aprova; você roda `estacionar --aplicar`). Decisão com ⏰: pergunte "decidir agora ou pausar?".

### /manha
1. `torre.py coletar --prs` + ClickUp (tasks do Ryan não fechadas, ordenadas por atualização).
2. Slack: sem conector por enquanto. Peça ao Ryan para colar menções e threads que importam; não invente.
3. Escolha no máximo 2 tasks de foco pelo critério de `regras.md` e aponte status do ClickUp que divergem do PR ou do agente.
4. Foco do dia que está estacionado (`coletar` → `estacionados`): sugira `torre.py retomar --task X --aplicar`.

### /daily
1. `torre.py coletar --git-desde <início do dia útil anterior> --prs`, `gh search prs --reviewed-by=@me --updated >=<dia>` e ClickUp.
2. Comece pelo `historico_hoje` do `coletar` (mudanças de estado registradas por `atualizar`; para "ontem", leia `~/.torre/historico/<dia>.jsonl`). Monte Ontem/Hoje/Bloqueios a partir dele e de `ultimo_passo` (feito), `proximo_passo` (hoje) e `bloqueio`, conferidos contra commits e PRs. Commit sem status vira item; status sem evidência não vira "feito".

### /weekly
1. `coletar --git-desde <segunda> --prs`, PRs mergeados na semana e ClickUp com status de release.
2. Para a missão, leia o arquivo de `progresso_missao` do config. Monte os dois cards; a versão da semana anterior está no histórico do Ryan, peça se precisar comparar.

### /fim-do-dia
1. `coletar`. Para cada item ativo, peça ao agente daquela aba (ou escreva você, se for esta sessão) o `proximo_passo` de amanhã. Não mande mensagem em outras abas sem o Ryan pedir: liste o que falta e ele cola.
2. `arquivar` (prévia): se houver concluídos, pergunte "arquivo estes N?" e só então rode `--aplicar`. Cards em "aba fechada" há mais de 3 dias úteis viram pergunta: pausar, concluir ou registrar em outra aba?
3. No fim, `torre.py painel`.
4. Agentes `sem_status` que mexeram em código: sugira `registrar`.
5. Feche com "Estacionar?": os cards `aguardando` com aba viva (`coletar` → `sugestao_estacionar`, os aguardando vêm primeiro). Só roda `estacionar --aplicar` depois do ok do Ryan.

### /thread <link ou texto colado>
1. Sem conector de Slack, use o texto colado. Sem texto, peça.
2. Responda Decidido / Pendente / Esperam de mim e um rascunho no tom de `voz.md`.

## Examples
- "status de todos os agentes" → `/varredura`; se pedir detalhe, tabela curta por agente com `coletar` (task, estado, último passo, próximo passo).
- "assumimos a PROJ-4950, vamos levar até o QA" → `registrar --task PROJ-4950 --titulo "Login configurável pelo CMS" --tipo codigo --branch feat/PROJ-4950` e segue a task.
- "atualiza pra daily" na segunda → `/daily` com "Sexta:".

## Problemas comuns
- `orca indisponível`: o Orca está fechado ou reiniciando. Repita em alguns segundos; não rode `orca open`. A varredura sai só com os arquivos de status.
- Item com "🅿 estacionado": aba fechada de propósito; volta com `torre.py retomar --task X --aplicar`.
- `retomar` abriu a aba mas não achou o pane novo: rode `registrar --task X` dentro da aba nova.
- Item com "aba fechada": o pane do status não existe mais. Pergunte se a task foi concluída, pausada ou mudou de aba (rode `registrar` na aba nova).
- "⚠ estado inválido": card editado à mão com valor fora da lista. Rode `torre.py migrar` (prévia), mostre ao Ryan e aplique com `--aplicar`; o backup dos cards fica com ele.
- "🗂 aba com N cards ativos": a aba foi reaproveitada. Pergunte qual assunto ficou nela e pause os outros (`atualizar --estado pausado`).
- "sem status" demais: agentes antigos sem registro. Sugira `registrar` só para os que mexem em código; os de pergunta avulsa podem ser ignorados.
