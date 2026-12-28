#!/bin/sh
# Liga a skill e os comandos deste repo ao Claude Code por symlink. Não sobrescreve nada que já exista.
set -eu
aqui=$(cd "$(dirname "$0")" && pwd)
liga() { if [ -e "$2" ] || [ -L "$2" ]; then echo "já existe, mantive: $2"; else ln -s "$1" "$2" && echo "ligado: $2"; fi; }
mkdir -p "$HOME/.claude/skills" "$HOME/.claude/commands"
liga "$aqui/skill" "$HOME/.claude/skills/torre-de-controle"
for c in "$aqui"/commands/*.md; do liga "$c" "$HOME/.claude/commands/$(basename "$c")"; done
