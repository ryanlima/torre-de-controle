# Formatos de saída (fixos)

Cada comando responde só no formato abaixo. Nada de introdução nem resumo final além da linha indicada. Link de task do ClickUp sempre como `[nome curto](url)`.

## /varredura (máx. 15 linhas)
Saída de `torre.py varredura` como está, num bloco de código. Depois, no máximo 2 linhas: "Agora: <a ação nº 1>" e, se houver estouro de WIP, "Pausar: <task> (<motivo>)". Se passou de 15 linhas, corte; não explique.
Legenda do script: 🔴 decisão minha (mais antiga primeiro, idade em dias úteis, ⏰ acima de 3) · ⚠ card com estado inválido · 🟠 alguém do time espera · 🟡 pronto pra review · ⚪ rodando sem atualizar · 🗂 aba com vários cards · ⏳ aguardando terceiros, por pessoa · ❔/🧹 abas sem card · 🅿 estacionado (aba fechada de propósito; a linha 🅿 do rodapé aparece só acima de `limite_agentes_vivos`, com quem estacionar). A última linha é o WIP (só rodando/travado) e o tamanho da fila de decisões.

## /manha
```
Foco hoje (máx. 2):
1. <task> — <por quê, ligado à regra de foco> — <primeiro passo>
2. ...
Precisa de mim antes: <até 3 itens da varredura, 1 linha cada>
ClickUp: <tasks com status desatualizado vs PR/agente, 1 linha cada, ou "ok">
Slack: <"sem conector — cole as threads que importam"> | <menções/DMs pendentes, 1 linha cada>
```
Até 12 linhas. Se o WIP estiver estourado, a 1ª linha é o aviso e a sugestão de pausa. Foco estacionado leva "(🅿 retomar: torre.py retomar --task X --aplicar)" no primeiro passo.

## /daily (pronto para colar no Slack)
````
```
Ontem:
• <entrega> (<task/PR>): <resultado em poucas palavras>
  – <detalhe só se mudar a leitura>
Hoje:
• <até 4 itens>
Bloqueios:
• <quem/o quê> | "sem bloqueios"
```
````
Na segunda-feira, "Ontem" vira "Sexta". Feriado: dia útil anterior. Depois do bloco, no máximo 3 linhas "Observações" (o que o Ryan deve conferir).

## /weekly (cards da weekly do time, sexta)
```
### Card 1: Missão
**| <nome da missão>**
<responsáveis>
**Objetivo:** <1 frase>
**Na release / Em produção** · **Em desenvolvimento** · **Próximos passos** (bullets curtos)

### Card 2: Tasks paralelas
**| Sustentação, segurança e estrutura**
**Segurança** · **Sustentação** · **Estrutura** (bullets: entrega + estado)

**Fala curta (~30s):** <3–4 frases>
**Antes de levar, confira:** <até 3 itens não verificados>
```

## /fim-do-dia
Para cada agente ativo, um bloco de 3 linhas e nada mais:
```
<TASK> [<estado>] → amanhã: <proximo_passo> · bloqueio: <ou "-">
```
Fecha com "Retomar primeiro: <task>" e, se houver agente parado esperando terceiro com aba viva:
```
Estacionar?: <TASK> (aguardando <pessoa> há <idade>), ... — torre.py estacionar --task X --aplicar
```

## /thread
```
Decidido: <1–2 linhas>
Pendente: <1–2 linhas>
Esperam de mim: <1 linha, ou "nada">
```
Rascunho de resposta (voz.md), num bloco de código, 1–3 frases.
