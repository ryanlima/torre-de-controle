#!/bin/sh
# Stop hook da torre-de-controle: grava sessao/cwd no card da aba e cobra a atualização do status, uma vez, quando ele está velho.
# Só age em sessão registrada (algum ~/.torre/agentes/*.md com "pane: $ORCA_PANE_KEY"). Shell puro, sem jq.
input=$(cat)
[ -n "${ORCA_PANE_KEY-}" ] || exit 0
dir="${TORRE_DIR:-$HOME/.torre}/agentes"
[ -d "$dir" ] || exit 0
# session_id e cwd do JSON do hook (uma linha); sessao alimenta o torre.py estacionar/retomar.
linha=$(printf '%s' "$input" | tr -d '\n')
sid=$(printf '%s' "$linha" | sed -n 's/.*"session_id"[[:space:]]*:[[:space:]]*"\([0-9A-Za-z-]*\)".*/\1/p')
cwd=$(printf '%s' "$linha" | sed -n 's/.*"cwd"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' | sed 's/\\\\/\\/g')  # C:\\x no JSON → C:\x
ativo=0
case "$linha" in *'"stop_hook_active":true'*|*'"stop_hook_active": true'*) ativo=1 ;; esac
# Cobra todos os cards ativos (não concluído/pausado) desta aba que passaram do limite.
limite=$(( ${TORRE_STALE_MIN:-20} * 60 ))
agora=$(date +%s)
velhos=""; n=0
for c in $(grep -l "^pane: ${ORCA_PANE_KEY}[[:space:]]*\$" "$dir"/*.md 2>/dev/null); do
  grep -Eq '^estado: (concluido|pausado)[[:space:]]*$' "$c" && continue
  n=$(( n + 1 ))
  idade=$(( agora - $(stat -c %Y "$c" 2>/dev/null || stat -f %m "$c") ))
  # Regrava só se mudou, e com o mtime antigo: a cobrança de 20 min usa o mtime.
  if [ -n "$sid" ] && ! { grep -qxF "sessao: $sid" "$c" && grep -qxF "cwd: $cwd" "$c"; }; then
    tmp="$c.tmp.$$"
    grep -v -e '^sessao:' -e '^cwd:' "$c" > "$tmp"
    printf 'sessao: %s\ncwd: %s\n' "$sid" "$cwd" >> "$tmp"
    touch -r "$c" "$tmp" && mv "$tmp" "$c"
  fi
  [ "$idade" -gt "$limite" ] || continue
  t=$(basename "$c" .md)
  velhos="${velhos}${velhos:+, }${t} ($(( idade / 60 )) min)"
done
[ "$ativo" = 0 ] || exit 0
[ -n "$velhos" ] || exit 0
extra=""
py=python3
case "$(uname -s)" in MINGW*|MSYS*|CYGWIN*) py=python ;; esac  # no Windows, python3 costuma ser só o atalho da Store
[ "$n" -gt 1 ] && extra=" Esta aba tem ${n} cards ativos: se o assunto mudou, pause o antigo (torre.py atualizar --estado pausado) ou rode registrar --trocar."
printf '{"decision":"block","reason":"torre-de-controle: status velho em %s. Atualize cada um com: %s ~/.claude/skills/torre-de-controle/scripts/torre.py atualizar --task <TASK> --estado <rodando|travado|precisa-de-mim|aguardando|pronto-pra-review|pausado|concluido> --ultimo \\"...\\" --proximo \\"...\\" --bloqueio \\"...\\" (frases curtas) e encerre o turno.%s"}\n' "$velhos" "$py" "$extra"
