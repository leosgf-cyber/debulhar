"""Etapa de clipes do debulhar: 1 MP4 mudo e curto por cena, para o catálogo mostrar a cena
se mexendo (comportamento de GIF, 10 a 20 vezes mais leve que GIF). Baixa qualidade de
propósito: é prévia, não entrega.

Lê os planos de _DECUPA/cenas/<slug>.json (saída de `debulhar cenas`; o vídeo vem do
campo "fonte") e grava _DECUPA/clipes/<slug>_cena_NNN.mp4 + clipes.json {"n": arquivo},
com n = número da CENA (1..N), o mesmo n do descricoes.json.

- Tira 1 quadro de cada ponta do plano (evita piscar o plano vizinho no loop).
- Cena maior que --max segundos fica só com o trecho do meio (bruto longo não pesa).
- Um ffmpeg por vez (vários em paralelo travam máquina modesta).

Uso:
  debulhar clipes --cenas "_DECUPA/cenas/<slug>.json" [--max 4] [--px 360] [--crf 34] [--fps 15] [--folha X.jpg]
"""
from __future__ import annotations
import argparse, json, shutil, subprocess, sys
from pathlib import Path


def fps_do(video: str) -> float:
    if shutil.which("ffprobe") is None:          # Mac Intel: sem ffprobe, lê pelo opencv
        import cv2
        c = cv2.VideoCapture(video)
        f = c.get(cv2.CAP_PROP_FPS)
        c.release()
        return f or 25.0
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                        "-show_entries", "stream=r_frame_rate", "-of", "csv=p=0", video],
                       capture_output=True, text=True).stdout.strip()
    try:
        num, den = r.split("/")
        return float(num) / float(den) or 25.0
    except (ValueError, ZeroDivisionError):
        return 25.0


def janela(ini: float, fim: float, fps: float, maximo: float) -> tuple:
    """(início, duração) do clipe: sem as pontas e no máximo `maximo` s, centrado."""
    q = 1.0 / fps
    if fim - ini > 4 * q:
        ini, fim = ini + q, fim - q
    dur = fim - ini
    if dur > maximo:
        ini += (dur - maximo) / 2
        dur = maximo
    return ini, max(dur, q)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--cenas", required=True, help="_DECUPA/cenas/<slug>.json")
    ap.add_argument("--saida", default=None, help="padrão: _DECUPA/clipes")
    ap.add_argument("--max", type=float, default=4.0, help="duração máxima do clipe (s)")
    ap.add_argument("--px", type=int, default=360, help="lado maior do clipe")
    ap.add_argument("--crf", type=int, default=34, help="maior = mais leve e pior")
    ap.add_argument("--fps", type=int, default=15, help="quadros/s do clipe (prévia)")
    ap.add_argument("--folha", default=None,
                    help="caminho .jpg: grava folha(s) com 1º/último quadro de cada clipe "
                         "(_01, _02... a cada 30 cenas); arquivo de trabalho, não entrega")
    a = ap.parse_args()

    cenas = Path(a.cenas).resolve()
    dados = json.loads(cenas.read_text(encoding="utf-8"))
    video, planos, slug = dados["fonte"], dados["planos"], cenas.stem
    saida = Path(a.saida) if a.saida else cenas.parent.parent / "clipes"
    saida.mkdir(parents=True, exist_ok=True)
    fps = fps_do(video)
    escala = (f"fps={a.fps},scale='if(gt(iw,ih),{a.px},-2)':'if(gt(iw,ih),-2,{a.px})':flags=lanczos")

    mapa, falhas, total = {}, [], 0
    for i, p in enumerate(planos):
        n = i + 1
        ini, dur = janela(float(p["in"]), float(p["out"]), fps, a.max)
        nome = f"{slug}_cena_{n:03d}.mp4"
        r = subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-ss", f"{ini:.3f}", "-i", video, "-t", f"{dur:.3f}",
             "-an", "-vf", escala, "-c:v", "libx264", "-preset", "slow", "-crf", str(a.crf),
             "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(saida / nome)],
            capture_output=True, text=True)
        arq = saida / nome
        if r.returncode or not arq.exists() or arq.stat().st_size == 0:
            falhas.append({"n": n, "erro": r.stderr.strip()[-300:]})
            continue
        mapa[str(n)] = nome
        total += arq.stat().st_size

    (saida / "clipes.json").write_text(json.dumps(mapa, ensure_ascii=False, indent=1),
                                       encoding="utf-8")
    folhas = folha_pontas(saida, mapa, Path(a.folha)) if a.folha else []
    print(json.dumps({"clipes": len(mapa), "cenas": len(planos), "pasta": str(saida),
                      "total_kb": round(total / 1024), "folhas": folhas, "falhas": falhas},
                     ensure_ascii=False, indent=1))
    return 1 if falhas else 0


def folha_pontas(pasta: Path, mapa: dict, destino: Path, por_folha: int = 30) -> list:
    """1º e último quadro de cada clipe, 3 cenas por linha, 30 por folha: é onde aparece
    o que o frame parado esconde (cortina, fade, objeto passando na frente da lente)."""
    import tempfile
    from PIL import Image, ImageDraw, ImageFont
    destino.parent.mkdir(parents=True, exist_ok=True)
    W, H = 176, 132
    try:
        fonte = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 16)
    except OSError:
        fonte = ImageFont.load_default()
    ns = sorted(mapa, key=int)
    saidas = []
    with tempfile.TemporaryDirectory() as tmp:
        for k in range(0, len(ns), por_folha):
            grupo = ns[k:k + por_folha]
            linhas = (len(grupo) + 2) // 3
            im = Image.new("RGB", (3 * (2 * W + 30), linhas * (H + 22)), "white")
            d = ImageDraw.Draw(im)
            for j, n in enumerate(grupo):
                x, y = (j % 3) * (2 * W + 30), (j // 3) * (H + 22)
                d.text((x + 4, y + 2), f"cena {n}: início | fim", fill="black", font=fonte)
                for c, args in enumerate((["-vf", "select=eq(n\\,0)"], None)):
                    jpg = Path(tmp) / f"{n}_{c}.jpg"
                    cmd = (["ffmpeg", "-v", "error", "-y", "-i", str(pasta / mapa[n]), *args,
                            "-frames:v", "1", str(jpg)] if args else
                           ["ffmpeg", "-v", "error", "-y", "-sseof", "-0.1", "-i",
                            str(pasta / mapa[n]), "-update", "1", str(jpg)])
                    subprocess.run(cmd, capture_output=True)
                    if jpg.exists():
                        t = Image.open(jpg).convert("RGB")
                        t.thumbnail((W, H))
                        im.paste(t, (x + c * (W + 4), y + 20))
            arq = destino.with_name(f"{destino.stem}_{k // por_folha + 1:02d}{destino.suffix}")
            im.save(arq, quality=80)
            saidas.append(str(arq))
    return saidas


if __name__ == "__main__":
    sys.exit(main())
