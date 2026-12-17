"""Motor de cenas do debulhar: o que a extração usa, sem dependência externa além de
ffmpeg/ffprobe e opencv. Detecção de corte em duas réguas (fixa + pico relativo),
medição de movimento/estabilidade por diferença de cinza, nitidez e brilho por frame.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import unicodedata
import uuid
from pathlib import Path

# corte de cena
SCENE_PISO = 0.05        # nota mínima para um pico relativo valer como corte
SCENE_RAZAO = 3.0        # pico relativo = nota >= RAZAO x média dos vizinhos
SCENE_JANELA = 2         # vizinhos de cada lado
SCENE_MIN_S = 0.4        # picos mais próximos que isso viram 1 corte

# amostragem e medidas do plano
FPS_AMOSTRA = 8
TETO_AMOSTRAS = 240
MIN_DUR_3F = 1.0         # plano menor que isso ganha só o frame do meio
MARGEM_S = 0.2
CV_ESTAVEL = 0.3
CV_TREMIDA = 0.7
MOV_ESTATICO = 1.0

MAX_DIM = 640            # lado maior dos frames extraídos


# ---------------------------------------------------------------- vídeo
def _fps(rate: str) -> float:
    try:
        n, d = rate.split("/")
        return round(float(n) / float(d), 6) if float(d) else 0.0
    except Exception:
        try:
            return float(rate)
        except Exception:
            return 0.0


def probe(path: str) -> dict:
    """ffprobe → {dur, fps, width, height}. Sem ffprobe (Mac Intel), lê pelo opencv."""
    if shutil.which("ffprobe") is None:
        import cv2
        c = cv2.VideoCapture(path)
        fps = c.get(cv2.CAP_PROP_FPS) or 0.0
        n = c.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0
        r = {"dur": n / fps if fps else 0.0, "fps": fps,
             "width": int(c.get(cv2.CAP_PROP_FRAME_WIDTH)), "height": int(c.get(cv2.CAP_PROP_FRAME_HEIGHT))}
        c.release()
        return r
    out = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json",
                          "-show_format", "-show_streams", path],
                         capture_output=True, text=True)
    try:
        d = json.loads(out.stdout)
    except Exception:
        d = {}
    vs = [s for s in d.get("streams", []) if s.get("codec_type") == "video"]
    v = vs[0] if vs else {}
    fmt = d.get("format", {})
    return {"dur": float(fmt.get("duration") or 0.0), "fps": _fps(v.get("r_frame_rate", "0/1")),
            "width": int(v.get("width") or 0), "height": int(v.get("height") or 0)}


def _parse_notas(text: str) -> list:
    """Saída do metadata=print → [(t, nota)] na ordem dos quadros."""
    notas, t = [], None
    for line in text.splitlines():
        m = re.search(r"pts_time:([0-9.]+)", line)
        if m:
            t = float(m.group(1))
            continue
        m = re.search(r"scene_score=([0-9.]+)", line)
        if m and t is not None:
            notas.append((t, float(m.group(1))))
    return notas


def cortes_por_nota(notas: list, thresh: float = 0.3, piso: float = SCENE_PISO,
                    razao: float = SCENE_RAZAO, janela: int = SCENE_JANELA,
                    min_s: float = SCENE_MIN_S) -> list:
    """notas [(t, nota)] → cortes. Corte = nota >= thresh OU pico relativo (nota >= piso
    E >= razao x média dos vizinhos). Picos a menos de min_s viram 1 corte (o maior)."""
    so = [n for _, n in notas]
    cand = []
    for i, (t, n) in enumerate(notas):
        viz = so[max(0, i - janela):i] + so[i + 1:i + 1 + janela]
        base = sum(viz) / len(viz) if viz else 0.0
        if n >= thresh or (n >= piso and n >= razao * max(base, 1e-3)):
            cand.append((t, n))
    out = []
    for t, n in cand:
        if out and t - out[-1][0] < min_s:
            if n > out[-1][1]:
                out[-1] = (t, n)
            continue
        out.append((t, n))
    return [round(t, 3) for t, _ in out]


def scene_cuts(path: str, thresh: float = 0.3) -> list:
    """Cortes de cena (segundos): nota de cena de TODOS os quadros pelo ffmpeg."""
    # O arquivo de saída vai por nome relativo, com o ffmpeg rodando na pasta temporária:
    # caminho de Windows (C:\...) quebra a sintaxe do filtro, e o erro sairia calado
    # (vídeo inteiro vira uma cena só).
    with tempfile.TemporaryDirectory() as td:
        r = subprocess.run(["ffmpeg", "-hide_banner", "-i", os.path.abspath(path), "-filter_complex",
                            "select='gte(scene,0)',metadata=print:file=notas.txt",
                            "-an", "-f", "null", "-"], capture_output=True, text=True, cwd=td)
        arq = Path(td) / "notas.txt"
        if not arq.exists():
            raise RuntimeError("ffmpeg não gerou as notas de cena: " + r.stderr[-300:])
        txt = arq.read_text(encoding="utf-8", errors="replace")
    return cortes_por_nota(_parse_notas(txt), thresh)


# ---------------------------------------------------------------- planos
def montar_planos(cortes: list, dur: float) -> list:
    """Cortes → planos [(in, out)] cobrindo [0, dur]."""
    if dur <= 0:
        return []
    pts = [0.0] + sorted(c for c in set(cortes) if 0 < c < dur) + [float(dur)]
    return [(a, b) for a, b in zip(pts, pts[1:]) if b > a]


def amostrar_plano(video: str, t_in: float, t_out: float, tempdir: str) -> list:
    """Amostras 160 px a FPS_AMOSTRA do plano → jpgs no tempdir."""
    Path(tempdir).mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-ss", str(t_in), "-to", str(t_out), "-i", video,
                    "-vf", f"fps={FPS_AMOSTRA},scale=160:-2", "-q:v", "5",
                    os.path.join(tempdir, "a%04d.jpg")], capture_output=True, text=True)
    return sorted(str(p) for p in Path(tempdir).glob("a*.jpg"))[:TETO_AMOSTRAS]


def timestamps_analise(t_in: float, t_out: float) -> list:
    """3 frames (in+margem, meio, out-margem); plano < 1 s = só o meio."""
    dur = t_out - t_in
    meio = t_in + dur / 2
    if dur < MIN_DUR_3F:
        return [round(meio, 3)]
    a = min(max(t_in + MARGEM_S, t_in), t_out)
    c = max(min(t_out - MARGEM_S, t_out), t_in)
    return [round(a, 3), round(meio, 3), round(c, 3)]


def movimento_norm(diffs: list) -> float | None:
    """Média dos diffs de cinza (0-255) → escala fixa 0-100."""
    if not diffs:
        return None
    return round(sum(diffs) / len(diffs) * (100.0 / 255.0), 1)


def estabilidade(diffs: list) -> str | None:
    """Coeficiente de variação do movimento → estavel | media | tremida.
    Estático (média ~0) é estável por definição."""
    if len(diffs) < 2:
        return None
    m = sum(diffs) / len(diffs)
    if m < MOV_ESTATICO:
        return "estavel"
    var = sum((x - m) ** 2 for x in diffs) / len(diffs)
    cv = (var ** 0.5) / m
    return "estavel" if cv < CV_ESTAVEL else ("tremida" if cv > CV_TREMIDA else "media")


def nitidez(jpg: str, grade: int = 4) -> float:
    """Nitidez da melhor região (CLAHE + pre-blur + Laplaciano por bloco)."""
    import cv2
    g = cv2.imread(jpg, cv2.IMREAD_GRAYSCALE)
    if g is None or g.size == 0:
        return float("inf")
    eq = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(g)
    eq = cv2.GaussianBlur(eq, (3, 3), 0)
    h, w = eq.shape
    melhor = 0.0
    for i in range(grade):
        for j in range(grade):
            t = eq[i * h // grade:(i + 1) * h // grade, j * w // grade:(j + 1) * w // grade]
            if t.size:
                melhor = max(melhor, cv2.Laplacian(t, cv2.CV_64F).var())
    return melhor


def brilho(jpg: str) -> float:
    import cv2
    g = cv2.imread(jpg, cv2.IMREAD_GRAYSCALE)
    if g is None or g.size == 0:
        return float("inf")
    return float(g.mean())


def sinais_das_amostras(paths: list) -> dict:
    """Amostras do plano → movimento, estabilidade, nitidez e brilho médios."""
    import cv2
    if len(paths) < 2:
        return {"movimento": None, "estabilidade": None, "nitidez": None, "brilho": None}
    diffs, prev = [], None
    for p in paths:
        g = cv2.imread(p, cv2.IMREAD_GRAYSCALE)
        if g is None:
            continue
        gf = g.astype("f")
        if prev is not None and prev.shape == gf.shape:
            diffs.append(float(abs(gf - prev).mean()))
        prev = gf
    nits = [v for v in (nitidez(p) for p in paths) if v != float("inf")]
    bris = [v for v in (brilho(p) for p in paths) if v != float("inf")]
    return {"movimento": movimento_norm(diffs), "estabilidade": estabilidade(diffs),
            "nitidez": round(sum(nits) / len(nits), 1) if nits else None,
            "brilho": round(sum(bris) / len(bris), 1) if bris else None}


# ---------------------------------------------------------------- arquivos
def slug(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-") or "x"


def nome_frame(slug_: str, n: int, t: float | None) -> str:
    """`<slug>_<NNNN>_<t>s.jpg` (t em segundos, 1 casa)."""
    base = f"{slug_}_{n:04d}"
    if t is not None:
        base += f"_{round(t, 1)}s"
    return base + ".jpg"


class Manifest:
    """Registro do que cada operação criou (manifest.json no destino), para desfazer."""

    def __init__(self, path: str):
        self.path = path
        try:
            self.ops = json.loads(Path(path).read_text(encoding="utf-8"))
        except Exception:
            self.ops = []

    def _save(self):
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        Path(self.path).write_text(json.dumps(self.ops, ensure_ascii=False, indent=2), encoding="utf-8")

    def begin(self, kind: str) -> str:
        op_id = uuid.uuid4().hex[:8]
        self.ops.append({"op_id": op_id, "kind": kind, "ts": time.time(), "created": []})
        self._save()
        return op_id

    def add(self, op_id: str, path: str, kind: str):
        for op in self.ops:
            if op["op_id"] == op_id:
                op["created"].append({"path": os.path.abspath(path), "kind": kind})
                break
        self._save()
