#!/usr/bin/env bash
# Grava a chave da API de IA (Anthropic) no .env.producao, sem mostrar a chave na tela nem no histórico.
# O assistente continua desligado até o administrador ligar em Configuração › Automação e IA e definir o
# limite de gasto do mês. Não reinicia nada: depois, rode implantar.sh.
# Uso: sudo ./ativar_ia.sh            (pede a chave e grava)
#      sudo ./ativar_ia.sh --remover  (apaga a chave: o assistente para de funcionar)
set -euo pipefail
dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
env="$dir/.env.producao"

[ -f "$env" ] || { echo "Falta $env (copie de .env.example)."; exit 1; }

sem_chave() {
  local tmp
  tmp="$(mktemp "$dir/.env.producao.XXXXXX")"
  grep -v '^ANTHROPIC_API_KEY=' "$env" > "$tmp" || true
  cat "$tmp" > "$env"
  rm -f "$tmp"
}

if [ "${1:-}" = "--remover" ]; then
  sem_chave
  chmod 600 "$env"
  echo "Chave da IA removida. Rode: sudo $dir/implantar.sh"
  exit 0
fi

read -rs -p "Cole a chave da API de IA e tecle Enter (nada aparece na tela): " chave
echo
if ! [[ "$chave" =~ ^sk-ant-[A-Za-z0-9_-]{20,}$ ]]; then
  echo "Isso não parece uma chave da Anthropic (começa com sk-ant-). Nada foi gravado."
  exit 1
fi
sem_chave
printf 'ANTHROPIC_API_KEY=%s\n' "$chave" >> "$env"
unset chave
chmod 600 "$env"
echo "Chave gravada (não foi mostrada). Próximo passo: sudo $dir/implantar.sh"
