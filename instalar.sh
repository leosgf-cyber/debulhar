#!/usr/bin/env bash
# Instala o debulhar como skill do Claude Code: programas, ambiente Python, modelo do
# whisper e um teste no fim. Pode rodar de novo quantas vezes quiser (atualiza).
#   ./instalar.sh
# Variáveis opcionais: DEBULHAR_DESTINO (padrão ~/.claude/skills/debulhar),
# DEBULHAR_PYTHON (python a usar), DEBULHAR_SEM_MODELO=1 (não baixa o modelo),
# DEBULHAR_MODELO_URL (outro modelo ggml, gravado no lugar do padrão).
set -euo pipefail
AQUI="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEST="${DEBULHAR_DESTINO:-$HOME/.claude/skills/debulhar}"
MODELO_URL="${DEBULHAR_MODELO_URL:-https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo.bin}"
passo() { printf '\n== %s\n' "$*"; }

passo "1/5 Programas: ffmpeg, yt-dlp, whisper.cpp"
if [ "$(uname)" = "Darwin" ]; then
  if ! command -v brew >/dev/null 2>&1; then
    for b in /opt/homebrew/bin/brew /usr/local/bin/brew; do
      if [ -x "$b" ]; then eval "$("$b" shellenv)"; break; fi
    done
  fi
  if ! command -v brew >/dev/null 2>&1; then
    echo "Falta o Homebrew. Instale pelas instruções de https://brew.sh e rode este script de novo."
    exit 1
  fi
  if [ "$(uname -m)" = "x86_64" ]; then
    echo "Mac Intel: o Homebrew não tem mais pacotes prontos para Intel e compila na hora."
    echo "Na primeira instalação isso pode levar de 1 a 2 horas. Deixe o Mac ligado na tomada."
  fi
  for f in ffmpeg yt-dlp whisper-cpp; do
    if brew list --versions "$f" >/dev/null 2>&1; then echo "ok $f"; continue; fi
    # No Intel (nível 3 de suporte) o brew às vezes devolve erro mesmo tendo instalado:
    # vale o que ficou instalado, não o código de saída.
    brew install "$f" || true
    brew list --versions "$f" >/dev/null 2>&1 || { echo "Não consegui instalar $f pelo Homebrew."; exit 1; }
  done
else
  for t in ffmpeg ffprobe yt-dlp whisper-cli python3 curl; do
    command -v "$t" >/dev/null 2>&1 || { echo "Falta $t: instale pelo gerenciador de pacotes e rode de novo."; exit 1; }
  done
fi

passo "2/5 Python 3.9 ou mais novo"
acha_py() {
  for c in "${DEBULHAR_PYTHON:-}" "$(brew --prefix 2>/dev/null || true)/bin/python3" python3; do
    if [ -n "$c" ] && command -v "$c" >/dev/null 2>&1 \
       && "$c" -c 'import sys; sys.exit(sys.version_info < (3, 9))' 2>/dev/null; then
      echo "$c"; return 0
    fi
  done
  return 1
}
PYBIN="$(acha_py || true)"
if [ -z "$PYBIN" ] && command -v brew >/dev/null 2>&1; then
  brew install python
  PYBIN="$(acha_py || true)"
fi
[ -n "$PYBIN" ] || { echo "Não achei Python 3.9 ou mais novo."; exit 1; }
echo "ok $("$PYBIN" --version)"

passo "3/5 Skill em $DEST"
if [ -f "$DEST/SKILL.md" ] && [ ! -f "$DEST/.debulhar-repo" ]; then
  antiga="$DEST.antes-$(date +%Y%m%d%H%M%S)"
  mv "$DEST" "$antiga"
  echo "já havia outra skill debulhar: guardada em $antiga"
fi
mkdir -p "$DEST"
( cd "$AQUI/skill" && tar cf - . ) | ( cd "$DEST" && tar xf - )
chmod +x "$DEST/debulhar"
echo "ok"

passo "4/5 Ambiente Python (opencv, numpy, pillow)"
[ -x "$DEST/.venv/bin/python" ] || "$PYBIN" -m venv "$DEST/.venv"
"$DEST/.venv/bin/python" -m pip install -q --upgrade pip
"$DEST/.venv/bin/python" -m pip install -q -r "$DEST/requirements.txt"
echo "ok"

passo "5/5 Modelo do whisper (1,6 GB, só na primeira vez)"
M="$DEST/modelos/ggml-large-v3-turbo.bin"
mkdir -p "$DEST/modelos"
if [ "${DEBULHAR_SEM_MODELO:-}" = "1" ]; then
  echo "pulado (DEBULHAR_SEM_MODELO=1)"
elif [ -f "$M" ] && [ "$(wc -c < "$M")" -gt 30000000 ] && [ -z "${DEBULHAR_MODELO_URL:-}" ]; then
  echo "ok, já estava baixado"
else
  curl -L --fail --retry 3 -C - -o "$M.parcial" "$MODELO_URL"
  mv "$M.parcial" "$M"
  echo "ok"
fi

passo "Teste"
"$DEST/.venv/bin/python" "$AQUI/testes/teste_motor.py" "$DEST"
bash "$AQUI/testes/teste_ponta_a_ponta.sh" "$DEST"
"$DEST/debulhar" checar || true
printf '\nPronto. No Claude Code, peça: /debulhar <link do reel ou caminho do vídeo>\n'
