#!/usr/bin/env bash
# Instala o debulhar como skill do Claude Code: programas, ambiente Python, modelo do
# whisper e um teste no fim. Pode rodar de novo quantas vezes quiser (atualiza).
#   ./instalar.sh
# Variáveis opcionais: DEBULHAR_DESTINO (padrão ~/.claude/skills/debulhar),
# DEBULHAR_PYTHON (python a usar), DEBULHAR_SEM_MODELO=1 (não baixa o modelo),
# DEBULHAR_MODELO_URL (outro modelo ggml, gravado no lugar do padrão),
# DEBULHAR_SEM_BREW=1 (caminho do Mac Intel, sem Homebrew; liga sozinho no Intel),
# DEBULHAR_VERSAO (commit instalado, gravado em .versao; a atualização automática passa),
# DEBULHAR_SEM_TESTE=1 (pula o teste do fim; a atualização automática usa, o GitHub já testou).
set -euo pipefail
AQUI="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEST="${DEBULHAR_DESTINO:-$HOME/.claude/skills/debulhar}"
MODELO_URL="${DEBULHAR_MODELO_URL:-https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo.bin}"
passo() { printf '\n== %s\n' "$*"; }
SEM_BREW="${DEBULHAR_SEM_BREW:-}"
[ "$(uname)" = "Darwin" ] && [ "$(uname -m)" = "x86_64" ] && SEM_BREW=1

passo "1/5 Programas: ffmpeg, whisper.cpp"
if [ "$SEM_BREW" = "1" ]; then
  # O Homebrew parou de gerar pacotes prontos para Mac Intel e compila tudo na hora
  # (no teste do GitHub, mais de 1 h e ainda falhou no whisper.cpp). Aqui Python,
  # ffmpeg e whisper vêm prontos pelo uv e pelo pip, sem compilar nada.
  echo "Mac Intel: sem Homebrew; Python, ffmpeg e whisper vêm prontos nos passos 2 e 4"
  command -v curl >/dev/null 2>&1 || { echo "Falta o curl."; exit 1; }
elif [ "$(uname)" = "Darwin" ]; then
  if ! command -v brew >/dev/null 2>&1; then
    for b in /opt/homebrew/bin/brew /usr/local/bin/brew; do
      if [ -x "$b" ]; then eval "$("$b" shellenv)"; break; fi
    done
  fi
  if ! command -v brew >/dev/null 2>&1; then
    echo "Falta o Homebrew. Instale pelas instruções de https://brew.sh e rode este script de novo."
    exit 1
  fi
  for f in ffmpeg whisper-cpp; do
    if brew list --versions "$f" >/dev/null 2>&1; then echo "ok $f"; else brew install "$f"; fi
  done
else
  for t in ffmpeg ffprobe whisper-cli python3 curl; do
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
if [ "$SEM_BREW" = "1" ]; then
  # Python 3.12 pronto (python-build-standalone) pelo uv: o pywhispercpp tem pacote
  # Intel até o 3.12, e o yt-dlp atual pede 3.10 ou mais novo.
  mkdir -p "$DEST/bin"
  UV="$(command -v uv || true)"
  if [ -z "$UV" ]; then
    curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR="$DEST/bin" UV_NO_MODIFY_PATH=1 sh >/dev/null
    UV="$DEST/bin/uv"
  fi
  "$UV" python install 3.12 >/dev/null
  DEBULHAR_PYTHON="$("$UV" python find 3.12)"
fi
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
VERSAO="${DEBULHAR_VERSAO:-$(git -C "$AQUI" rev-parse HEAD 2>/dev/null || echo desconhecida)}"
echo "$VERSAO" > "$DEST/.versao"
echo "ok (versão ${VERSAO:0:7})"

passo "4/5 Ambiente Python (opencv, numpy, pillow, yt-dlp)"
[ -x "$DEST/.venv/bin/python" ] || "$PYBIN" -m venv "$DEST/.venv"
"$DEST/.venv/bin/python" -m pip install -q --upgrade pip
"$DEST/.venv/bin/python" -m pip install -q -U -r "$DEST/requirements.txt"
if [ "$SEM_BREW" = "1" ]; then
  # pywhispercpp 1.2.0 é a última com pacote pronto para Intel; a mais nova compila e
  # fica apontando para a pasta temporária da compilação. --only-binary proíbe compilar.
  "$DEST/.venv/bin/python" -m pip install -q -U --only-binary=:all: "pywhispercpp==1.2.0" imageio-ffmpeg
  mkdir -p "$DEST/bin"
  ln -sf "$("$DEST/.venv/bin/python" -c 'import imageio_ffmpeg as f; print(f.get_ffmpeg_exe())')" "$DEST/bin/ffmpeg"
  printf '#!/bin/sh\nexec "%s/.venv/bin/python" "%s/whisper_py.py" "$@"\n' "$DEST" "$DEST" > "$DEST/bin/whisper-cli"
  chmod +x "$DEST/bin/whisper-cli"
  echo "ffmpeg e whisper prontos em $DEST/bin"
fi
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
if [ "${DEBULHAR_SEM_TESTE:-}" = "1" ]; then
  echo "pulado (DEBULHAR_SEM_TESTE=1)"
else
  "$DEST/.venv/bin/python" "$AQUI/testes/teste_motor.py" "$DEST"
  bash "$AQUI/testes/teste_ponta_a_ponta.sh" "$DEST"
fi
"$DEST/debulhar" checar || true
printf '\nPronto. No Claude Code, peça: /debulhar <link do reel ou caminho do vídeo>\n'
