"""Substituto do whisper-cli para o Mac Intel, onde o Homebrew não tem mais whisper.cpp pronto.

Usa o pywhispercpp (whisper.cpp empacotado para Python, com pacote pronto para Intel) e
imprime no mesmo formato do whisper-cli: [00:00:00.000 --> 00:00:02.000]   texto.
Aceita os argumentos que o debulhar usa: -m modelo, -l idioma, -f wav, -mc N, -np.
"""
from __future__ import annotations
import argparse, os, sys


def hms(cs: int) -> str:
    ms = int(cs) * 10
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}.{ms:03d}"


def main() -> int:
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("-m", dest="modelo", required=True)
    ap.add_argument("-l", dest="idioma", default="auto")
    ap.add_argument("-f", dest="wav", required=True)
    ap.add_argument("-mc", dest="contexto", type=int, default=None)
    ap.add_argument("-np", action="store_true")
    a, _ = ap.parse_known_args()
    from pywhispercpp.model import Model
    m = Model(a.modelo, n_threads=max(1, (os.cpu_count() or 2) - 1),
              print_progress=False, print_realtime=False)
    extra = {} if a.contexto is None else {"n_max_text_ctx": a.contexto}
    for seg in m.transcribe(a.wav, language=a.idioma, **extra):
        print(f"[{hms(seg.t0)} --> {hms(seg.t1)}]  {seg.text}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
