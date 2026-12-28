# Regras da torre (editável)

O `torre.py` lê as duas linhas de limite abaixo; o resto é lido pelo agente ao montar `/manha` e `/varredura`.

## Limite de trabalho em andamento (WIP)
- limite_codigo: 2
- limite_pesquisa: 3
- limite_agentes_vivos: 6
- WIP conta só agente trabalhando: estado `rodando` ou `travado`. O limite de código vem da memória do Mac e do checkout.
- `precisa-de-mim` não é WIP, é a **fila de decisões**: sem limite, ordenada pela mais antiga. Acima de 3 dias úteis aparece "⏰ decidir ou pausar", e o `/manha` pergunta qual das duas.
- `aguardando` (esperando terceiro, com `espera_de: Nome`) não conta em nenhum dos dois e aparece agrupado por pessoa.
- `pronto-pra-review`, `pausado` e `concluido` não contam.
- Task nova só entra se outra sair. Ao estourar, avise e sugira pausar, nesta ordem: a que está `travado` por terceiro (vira `aguardando`), depois a de menor prioridade no ClickUp, depois a mais antiga sem avanço.
- Pausar = estado `pausado`, com `proximo_passo` dizendo de onde retomar. `pausado` não conta no WIP e não aparece na varredura.

## Agentes vivos e estacionar
- Teto de processos `claude` vivos: `limite_agentes_vivos` acima (contados pelo `ps` da máquina, sem os bots de `~/.orca/bots`). Cada um segura 300–500 MB; o Mac travou em 18/12 com ~20.
- Aba aberta não é lembrete: a pendência mora no card. Agente parado esperando terceiro ou decisão vai para `torre.py estacionar --task X --aplicar` (fecha o terminal e guarda `sessao`/`cwd`); o card segue na fila com 🅿.
- Acima do teto, estacionar nesta ordem: `aguardando` há mais tempo > `precisa-de-mim` mais antigo > o resto. Agente `working` não se estaciona.
- Para voltar: `torre.py retomar --task X --aplicar` (aba nova com `claude --resume`). Worktree apagada: o comando mostra como recriar; não recria sozinho.

## Uma aba, um card ativo
- Assunto novo numa aba que já tem card ativo: `registrar --trocar` (pausa o anterior com "retomar em outra aba") ou `--junto`, se for de propósito.
- Card concluído há 2 dias úteis ou mais sai da pasta com `torre.py arquivar --aplicar` (vai para `agentes/arquivo/`).

## Publicação em base de conhecimento compartilhada
- Card que não está `concluido` não publica na base de conhecimento: investigação, medição ou hipótese ainda aberta fica no card e em arquivo local.
- Depois do "fechou" do Ryan, o conhecimento durável e verificado segue a regra da organização. Na dúvida, pergunte antes; não há como apagar um registro publicado.

## Ordem da varredura (desbloqueio primeiro)
1. Agente travado ou `precisa-de-mim` esperando eu (decisão, aprovação, credencial, resposta).
2. Alguém do time bloqueado por mim (`bloqueia:` preenchido: review pedido, resposta devida, build pro QA).
3. `pronto-pra-review`: pedir review, gerar build, mover task.
4. O resto. `rodando` em dia não aparece.

## Worktree
- Só agente que mexe em código ocupa o checkout. Análise e pesquisa rodam sem worktree (`tipo: pesquisa`).
- O checkout principal do repo fica reservado pra rodar o mobile (Metro + simulador). Agente que só precisa editar, testar e rodar gates vai pro worktree da task (node_modules em symlink: gates sim, Metro não). PWA roda em qualquer lugar (navegador).
- Mac com pouca memória: worktree novo só com motivo; reaproveitar os que já existem (`git worktree list`).

## Skill por tipo de task (prompts dos agentes)
- Criação (feature, tela, integração, task de produto): sempre `tlc-spec-driven`, com a spec aprovada pelo Ryan antes de implementar.
- Bug: sempre `superpowers:systematic-debugging`, com a causa raiz antes do fix.
- Todo prompt que a torre manda a um agente nomeia a skill. Numa task mista, o bug segue o debugging e o resto segue a spec.

## Foco do dia (/manha)
- No máximo 2 tasks de foco. Critério: destrava alguém > tem prazo/release > missão do quarter > o resto.
