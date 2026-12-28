#!/bin/sh
# Liga a skill e os comandos deste repo ao Claude Code por symlink. Não sobrescreve nada que já exista.
# No Windows (Git Bash) copia, porque symlink exige modo desenvolvedor. Depois de um git pull, rode
# ./install.sh --atualizar para copiar de novo (mantém o regras.md e o voz.md instalados, que são editáveis).
set -eu
aqui=$(cd "$(dirname "$0")" && pwd)
copia() {
  if [ ! -e "$2" ]; then cp -R "$1" "$2" && echo "copiado: $2"
  elif [ "$atualizar" = 0 ]; then echo "já existe, mantive: $2 (--atualizar copia de novo)"
  elif [ -d "$1" ]; then
    for f in "$1"/*; do
      case "$(basename "$f")" in regras.md|voz.md) [ ! -e "$2/$(basename "$f")" ] || continue ;; esac
      cp -R "$f" "$2/"
    done; echo "atualizado: $2"
  else cp "$1" "$2" && echo "atualizado: $2"; fi
}
atualizar=0; [ "${1-}" != --atualizar ] || atualizar=1
case "$(uname -s)" in MINGW*|MSYS*|CYGWIN*) modo=copia ;; *) modo=liga ;; esac
liga() { if [ -e "$2" ] || [ -L "$2" ]; then echo "já existe, mantive: $2"; else ln -s "$1" "$2" && echo "ligado: $2"; fi; }
mkdir -p "$HOME/.claude/skills" "$HOME/.claude/commands"
$modo "$aqui/skill" "$HOME/.claude/skills/torre-de-controle"
for c in "$aqui"/commands/*.md; do $modo "$c" "$HOME/.claude/commands/$(basename "$c")"; done
