#!/usr/bin/env bash
# Teste de ponta a ponta com um vídeo sintético gerado pelo próprio ffmpeg (sem material
# de terceiros): 4 cenas → cenas, clipes, curadoria, catálogo, mescla e trilha.
#   bash testes/teste_ponta_a_ponta.sh [pasta da skill instalada]
set -euo pipefail
SK="${1:-$HOME/.claude/skills/debulhar}"
DB="$SK/debulhar"
[ -d "$SK/bin" ] && PATH="$SK/bin:$PATH"   # Mac Intel: ffmpeg do instalador
export PYTHONUTF8=1 PYTHONIOENCODING=utf-8
PY="$SK/.venv/bin/python"
[ -x "$PY" ] || PY="$SK/.venv/Scripts/python.exe"
[ -x "$PY" ] || PY="$(command -v python3 || command -v python)"
T="$(mktemp -d)"
export DEBULHAR_BIBLIOTECA="$T/biblioteca"   # o teste nunca mexe na biblioteca da pessoa
trap '"$DB" painel --parar >/dev/null 2>&1 || true; rm -rf "$T"' EXIT
falha() { echo "FALHOU: $*" >&2; exit 1; }
campo() { "$PY" -c "import json,sys; d=json.load(sys.stdin); print(eval(sys.argv[1]))" "$1"; }

echo "-- yt-dlp"
"$DB" baixar --version >/dev/null || falha "yt-dlp não roda"

echo "-- vídeo sintético de 4 cenas (7 s)"
ffmpeg -v error -y \
  -f lavfi -i "color=c=0xd62828:s=640x360:r=25:d=1.5" \
  -f lavfi -i "testsrc=s=640x360:r=25:d=2" \
  -f lavfi -i "color=c=0x1d4ed8:s=640x360:r=25:d=1" \
  -f lavfi -i "smptebars=s=640x360:r=25:d=2.5" \
  -f lavfi -i "sine=frequency=440:duration=7" \
  -filter_complex "[0:v][1:v][2:v][3:v]concat=n=4:v=1:a=0,format=yuv420p[v]" \
  -map "[v]" -map 4:a -c:v libx264 -c:a aac -shortest "$T/teste.mp4"

echo "-- cenas"
out="$("$DB" cenas --video "$T/teste.mp4")"
n="$(printf '%s' "$out" | campo 'd["n_planos"]')"
[ "$n" = "4" ] || falha "esperava 4 cenas, achei $n"
D="$T/_DECUPA"

echo "-- clipes"
out="$("$DB" clipes --cenas "$D/cenas/teste.json" --folha "$T/pontas.jpg")"
[ "$(printf '%s' "$out" | campo 'd["clipes"]')" = "4" ] || falha "esperava 4 clipes"
[ -s "$T/pontas_01.jpg" ] || falha "folha de pontas não saiu"

echo "-- descrições de teste + curadoria"
manter="$("$PY" - "$D" <<'PYEOF'
import json, sys, pathlib
D = pathlib.Path(sys.argv[1])
planos = json.loads((D / "cenas/teste.json").read_text())["planos"]
frames = json.loads((D / "frames/teste.json").read_text())["frames"]
descs, secs, manter = [], [], []
for i, p in enumerate(planos, 1):
    meio = (p["in"] + p["out"]) / 2
    nome, t = min(((n, t) for n, t in frames.items() if p["in"] <= t <= p["out"]),
                  key=lambda x: abs(x[1] - meio))
    manter.append(str(int(nome.split("_")[1])))
    descs.append({"n": i, "t": t, "img": nome, "desc": f"Cena de teste {i}, depois da cena {max(1, i - 1)}."})
    nota = f"{p['dur']:.2f}s. Quadro sintético."
    secs.append({"eyebrow": "Teste", "nome": f"CENA {i} · {p['in']:.2f}–{p['out']:.2f}s · Cena {i}",
                 "de": i, "ate": i, "nota": nota})
(D / "descricoes.json").write_text(json.dumps(descs, ensure_ascii=False))
(D / "secoes.json").write_text(json.dumps(secs, ensure_ascii=False))
(D / "selos.json").write_text("{}")
(D / "panorama.txt").write_text("São 4 cenas de teste; a cena 4 fecha e as cenas 1 a 3 abrem.")
print(",".join(manter))
PYEOF
)"
"$DB" curar --sidecar "$D/frames/teste.json" --manter "$manter" >/dev/null

catalogo() {
  "$DB" catalogo --descricoes "$D/descricoes.json" --frames "$D/frames" \
    --secoes "$D/secoes.json" --selos "$D/selos.json" --tema claro \
    --mesclar --titulo "Teste" --meta "$1 cenas" \
    --panorama "$(cat "$D/panorama.txt")" --saida "$T/catalogo.html" ${2:-} >/dev/null
}
conta() { grep -o "$1" "$T/catalogo.html" | wc -l | tr -d ' '; }

echo "-- catálogo"
catalogo 4
[ "$(conta 'class="seq"')" = "4" ] || falha "catálogo sem 4 takes"
[ "$(conta '<video class="clip')" = "4" ] || falha "catálogo sem 4 clipes"
[ "$(conta 'id="mx-liga"')" = "1" ] || falha "barra de mescla não apareceu"
[ "$(conta 'class="semimg"')" = "0" ] || falha "take sem imagem"

echo "-- cena sem clipe não vira catálogo parado"
mv "$D/clipes" "$D/clipes_fora"
if catalogo 4 2>/dev/null; then falha "catálogo saiu sem os clipes em loop"; fi
catalogo 4 --sem-clipes || falha "--sem-clipes não montou"
[ "$(conta '<video class="clip')" = "0" ] || falha "--sem-clipes trouxe vídeo"
mv "$D/clipes_fora" "$D/clipes"

echo "-- mescla nos dados (cenas 2 e 3)"
out="$("$DB" mesclar --decupa "$D" --mesclas "2-3")"
[ "$(printf '%s' "$out" | campo 'd["cenas_agora"]')" = "3" ] || falha "mescla não deu 3 cenas"
[ "$(printf '%s' "$out" | campo 'd["reescrever"]')" = "[2]" ] || falha "mescla não pediu reescrita da cena 2"
grep -q "São 3 cenas" "$D/panorama.txt" || falha "panorama não recontou"
grep -q "a cena 3 fecha" "$D/panorama.txt" || falha "panorama não renumerou a menção"
grep -q '"CENA 3 · ' "$D/secoes.json" || falha "seção da antiga cena 4 não virou CENA 3"
[ "$(campo 'len(d)' < "$D/clipes/clipes.json")" = "3" ] || falha "clipes não foram refeitos"
catalogo 3
[ "$(conta 'class="seq"')" = "3" ] || falha "catálogo depois da mescla sem 3 takes"
[ "$(conta 'class="semimg"')" = "0" ] || falha "take sem imagem depois da mescla"
if grep -qi "mesclad" "$T/catalogo.html"; then falha "catálogo cita a mescla"; fi

echo "-- biblioteca e painel"
out="$("$DB" biblioteca listar)"
[ "$(printf '%s' "$out" | campo 'len(d["itens"])')" = "1" ] || falha "refazer o catálogo duplicou ou não guardou o item"
id="$(printf '%s' "$out" | campo 'd["itens"][0]["id"]')"
"$DB" biblioteca organizar --id "$id" --categoria "Teste" --colecao "Luz" >/dev/null
url="$("$DB" painel --sem-abrir | tr -d '\r')" || { cat "$DEBULHAR_BIBLIOTECA/painel.log"; falha "painel não abriu"; }
[ "$("$DB" painel --sem-abrir | tr -d '\r')" = "$url" ] || falha "abriu um segundo painel"
curl -fsS --noproxy '*' "${url}api/itens" | grep -q '"Luz"' || falha "painel não mostra a coleção"
curl -fsS --noproxy '*' "${url}catalogo/$id" | grep -q '<video class="clip"' || falha "painel não abre o catálogo"
"$DB" painel --parar >/dev/null
if curl -fsS --noproxy '*' -m 3 "$url" >/dev/null 2>&1; then falha "painel não parou"; fi

if [ -f "${DEBULHAR_MODELO:-$SK/modelos/ggml-large-v3-turbo.bin}" ]; then
  echo "-- trilha"
  "$DB" trilha "$T/teste.mp4" > "$T/trilha.log" 2>&1 || { tail -20 "$T/trilha.log"; falha "whisper não rodou"; }
else
  echo "-- trilha pulada (modelo do whisper não baixado)"
fi
echo "TUDO CERTO"
