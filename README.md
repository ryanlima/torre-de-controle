# Torre de controle

Orquestração pessoal de agentes Claude Code rodando em abas do [Orca](https://github.com/stablyai/orca). Cada agente mantém um card de status; a torre junta tudo em filas curtas ("precisa de mim", pronto pra review, aguardando terceiros), monta daily, weekly e handoff de fim de dia, e controla o limite de trabalho em andamento (WIP) e de agentes vivos.

A torre trabalha com leitura e rascunho: a instrução é não mandar mensagem nem mudar task sem confirmação. Isso é regra de prompt, não uma trava técnica, e um agente pode descumprir. Se precisar de garantia, use as permissões ou um hook `PreToolUse` do Claude Code.

![Radar da torre com cards de exemplo: a varredura gira, um card abre com a decisão pendente e depois aparecem os agentes trabalhando](docs/radar.gif)

*Radar no Orca, com dados fictícios. Quanto mais longe do centro, mais tempo o agente está naquele estado.*

## O que tem aqui

| Pasta | O que é |
| --- | --- |
| `skill/` | A skill do Claude Code: `SKILL.md`, `regras.md` (WIP e prioridade, editável), `voz.md` (tom das mensagens), `references/formatos.md` (formato fixo de cada comando), `scripts/torre.py` (CLI só com stdlib), `scripts/stop-hook.sh` e os testes |
| `commands/` | Slash commands `/manha`, `/varredura`, `/daily`, `/weekly`, `/fim-do-dia` e `/thread`, que chamam a skill |
| `plugin-radar/` | Plugin do Orca com o painel visual (radar): cards por estado, conversa com a torre, estacionar e retomar agentes |
| `exemplos/agentes/` | Cards fictícios para testar sem dados reais |

## Comandos

Rode na aba da torre, dentro do Claude Code. Eles leem os dados e devolvem texto: não enviam mensagem nem mudam task sem a sua confirmação (com a ressalva do início deste README).

| Comando | O que faz | Quando usar |
| --- | --- | --- |
| `/manha` | Escolhe até 2 tasks de foco, com o primeiro passo de cada uma, e aponta o que precisa de você antes e quais tasks estão com status desatualizado no ClickUp | Ao começar o dia |
| `/varredura` | Mostra uma fila de até 15 linhas, por ordem de desbloqueio: o que depende de você, quem do time está esperando e o que está pronto pra review. Fecha com a próxima ação | Várias vezes ao dia |
| `/daily` | Monta Ontem / Hoje / Bloqueios a partir dos cards, commits e PRs, pronto para colar no Slack | Antes da daily |
| `/weekly` | Monta os cards da weekly (missão e tasks paralelas) e uma fala de ~30s | No fim da semana |
| `/fim-do-dia` | Lista o próximo passo de cada agente ativo, sugere quais estacionar e diz qual retomar primeiro amanhã | Ao encerrar o dia |
| `/thread <texto>` | Resume uma thread do Slack em Decidido / Pendente / Esperam de mim e rascunha a resposta. Cole o texto da thread: não há conector do Slack | Quando a thread ficou longa |

Estacionar e retomar um agente é pelo radar ou pelo script (sem `--aplicar`, só mostra a prévia):

```sh
# fecha o terminal do agente parado e guarda a sessão no card
python3 ~/.claude/skills/torre-de-controle/scripts/torre.py estacionar --task PROJ-101 --aplicar

# abre uma aba nova e continua a mesma sessão
python3 ~/.claude/skills/torre-de-controle/scripts/torre.py retomar --task PROJ-101 --aplicar
```

## Instalação

```sh
./install.sh            # cria symlinks em ~/.claude/skills e ~/.claude/commands
```

No Windows, rode pelo Git Bash: o script copia em vez de criar symlink (depois de um `git pull`, `./install.sh --atualizar`). Use `python` no lugar de `python3` nos comandos abaixo.

Depois, adicione o Stop hook em `~/.claude/settings.json`:

```json
{
  "hooks": {
    "Stop": [
      { "hooks": [ { "type": "command", "command": "sh ~/.claude/skills/torre-de-controle/scripts/stop-hook.sh", "timeout": 5 } ] }
    ]
  }
}
```

Radar (opcional, macOS e Windows: os caminhos do Orca e do Chrome ficam em `plugin-radar/src/worker.ts`), com o Orca aberto:

```sh
cd plugin-radar
orca plugin validate .
orca plugin dev watch .
```

## Uso rápido

```sh
# fila com os cards de exemplo
TORRE_DIR=$PWD/exemplos python3 skill/scripts/torre.py varredura

# dentro de uma sessão de agente, ao assumir uma task
python3 ~/.claude/skills/torre-de-controle/scripts/torre.py registrar --task PROJ-101 --titulo "..." --tipo codigo --branch fix/PROJ-101

# testes
python3 -m unittest discover -s skill/scripts/tests
```

Variáveis: `TORRE_DIR` (padrão `~/.torre`), `TORRE_STALE_MIN` (minutos até o Stop hook cobrar atualização do card, padrão 20).

## Card de status

Um arquivo por task em `$TORRE_DIR/agentes/<TASK>.md`, um campo por linha (`task`, `link`, `titulo`, `tipo`, `estado`, `branch`, `pane`, `ultimo_passo`, `proximo_passo`, `bloqueio`, `espera_de`, `bloqueia`, `atualizado_em`). Estados: `rodando`, `travado`, `precisa-de-mim`, `pronto-pra-review`, `aguardando`, `pausado`, `concluido`. Veja `exemplos/agentes/`.

## Observações

- Ajustado para o fluxo de um time específico (GitHub pelo `gh`, ClickUp pelo conector do Claude e Slack por texto colado). Para os links de PR, crie `~/.torre/config.json` com `{"github_owner": "sua-org", "repo_padrao": "~/projetos/seu-repo", "setup_repo": "yarn install", "progresso_missao": "~/caminho/PROGRESSO.md"}` (fica fora do repo).
- Não guarde dados de trabalho neste repositório: cards, histórico, conversa e estudos ficam em `~/.torre`, fora daqui.
