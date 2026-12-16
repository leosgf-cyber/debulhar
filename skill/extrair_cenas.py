"""Etapa de cenas do debulhar: divide UM vídeo em cenas e tira os frames de cada uma.

Cortes em 2 limiares (duro + suave, que pega dissolve) → planos → movimento e
estabilidade medidos por pixel → 3 frames por plano (início, meio, fim) → frame
repetido descartado por diferença de cinza. Grava:
  _DECUPA/frames/<slug>_<NNNN>_<t>s.jpg + sidecar <slug>.json
  _DECUPA/cenas/<slug>.json (planos com in/out, movimento, estabilidade...)
e imprime um resumo JSON.

  debulhar cenas --video CAMINHO.mp4 [--dest PASTA/_DECUPA]
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import motor  # noqa: E402
import cv2    # noqa: E402


def _extrai(video, t, out_path):
    subprocess.run(["ffmpeg", "-y", "-ss", str(max(0.0, t)), "-i", video,
                    "-frames:v", "1", "-q:v", "3",
                    "-vf", f"scale=w={motor.MAX_DIM}:h={motor.MAX_DIM}:force_original_aspect_ratio=decrease",
                    out_path], capture_output=True)
    return os.path.exists(out_path)


def _cinza160(p):
    g = cv2.imread(p, cv2.IMREAD_GRAYSCALE)
    if g is None:
        return None
    h, w = g.shape
    esc = 160.0 / max(h, w)
    return cv2.resize(g, (max(1, int(w * esc)), max(1, int(h * esc)))).astype("f")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--video", required=True)
    ap.add_argument("--dest", default=None, help="padrão: <pasta do vídeo>/_DECUPA")
    ap.add_argument("--thresh-duro", type=float, default=0.3)
    ap.add_argument("--thresh-suave", type=float, default=0.10,
                    help="pega dissolve e transição que o limiar duro perde")
    ap.add_argument("--diff-igual", type=float, default=2.0,
                    help="diferença média de cinza (0-255) abaixo disso = frame repetido")
    ap.add_argument("--denso-mov", type=float, default=15.0,
                    help="plano de 3 s ou mais com movimento acima disso ganha 1 frame/s extra")
    a = ap.parse_args()

    video = os.path.abspath(a.video)
    dest = a.dest or os.path.join(os.path.dirname(video), "_DECUPA")
    info = motor.probe(video)
    dur = info["dur"]
    if dur <= 0:
        print(json.dumps({"erro": f"duração inválida em {video}"}, ensure_ascii=False))
        return 1
    cuts_duros = motor.scene_cuts(video, thresh=a.thresh_duro)
    cuts_suaves = motor.scene_cuts(video, thresh=a.thresh_suave)
    cuts = list(cuts_duros)
    for c in cuts_suaves:
        if all(abs(c - d) >= 0.15 for d in cuts):
            cuts.append(c)
    planos_io = motor.montar_planos(cuts, dur)

    planos = []
    for a_, b in planos_io:
        td = tempfile.mkdtemp(prefix="dbl_px_")
        try:
            s = motor.sinais_das_amostras(motor.amostrar_plano(video, a_, b, td))
        finally:
            shutil.rmtree(td, ignore_errors=True)
        ts = motor.timestamps_analise(a_, b)
        if (b - a_) >= 3.0 and (s["movimento"] or 0) >= a.denso_mov:
            t = a_ + 1.0
            extra = []
            while t < b - 0.3:
                extra.append(round(t, 3))
                t += 1.0
            ts = sorted(set(ts + extra))
        planos.append({"in": round(a_, 3), "out": round(b, 3), "dur": round(b - a_, 3),
                       **s, "corte": "duro" if a_ == 0 or any(abs(a_ - d) < 0.15 for d in cuts_duros)
                       else "suave", "ts": ts})

    slug = motor.slug(Path(video).stem)
    frames_dir = Path(dest) / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    velhos = sorted(frames_dir.glob(f"{slug}_*.jpg"))
    if velhos:                         # rodada anterior: guarda, não apaga
        guarda = frames_dir / "descartados" / f"rodada_{time.strftime('%Y%m%d_%H%M%S')}"
        guarda.mkdir(parents=True, exist_ok=True)
        for v in velhos:
            os.replace(v, guarda / v.name)
    work = tempfile.mkdtemp(prefix="dbl_kf_")
    mantidos, prev_g, n, dups = [], None, 0, 0
    for pi, p in enumerate(planos):
        for j, t in enumerate(p["ts"]):
            cand = os.path.join(work, f"c_{pi}_{j}.jpg")
            if not _extrai(video, t, cand):
                continue
            g = _cinza160(cand)
            if (j > 0 and prev_g is not None and g is not None
                    and prev_g.shape == g.shape
                    and float(abs(g - prev_g).mean()) < a.diff_igual):
                dups += 1
                os.remove(cand)
                continue
            n += 1
            nome = motor.nome_frame(slug, n, t)
            os.replace(cand, frames_dir / nome)
            mantidos.append({"nome": nome, "t": t, "plano": pi})
            prev_g = g
    shutil.rmtree(work, ignore_errors=True)

    manifest = motor.Manifest(os.path.join(dest, "manifest.json"))
    op = manifest.begin("debulhar_cenas")
    sidecar = frames_dir / f"{slug}.json"
    sidecar.write_text(json.dumps(
        {"fonte": video, "frames": {m["nome"]: m["t"] for m in mantidos},
         "amostra": "cenas3f", "descartados": {}}, ensure_ascii=False, indent=2), encoding="utf-8")
    manifest.add(op, str(sidecar), "file")
    for m in mantidos:
        manifest.add(op, str(frames_dir / m["nome"]), "file")

    cdir = Path(dest) / "cenas"
    cdir.mkdir(parents=True, exist_ok=True)
    st = os.stat(video)
    (cdir / f"{slug}.json").write_text(json.dumps(
        {"fonte": video, "assinatura": {"mtime": st.st_mtime, "tamanho": st.st_size},
         "planos": [{k: v for k, v in p.items() if k != "ts"} for p in planos]},
        ensure_ascii=False, indent=2), encoding="utf-8")
    manifest.add(op, str(cdir / f"{slug}.json"), "file")

    print(json.dumps({"slug": slug, "dur": dur, "fps": info["fps"],
                      "res": f'{info["width"]}x{info["height"]}',
                      "dest": dest, "n_planos": len(planos), "n_frames": len(mantidos),
                      "dup_descartados": dups,
                      "planos": [{"n": i + 1, "in": p["in"], "out": p["out"], "dur": p["dur"],
                                  "mov": p["movimento"], "estab": p["estabilidade"]}
                                 for i, p in enumerate(planos)],
                      "frames": [dict(m, cena=m["plano"] + 1) for m in mantidos]},
                     ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
