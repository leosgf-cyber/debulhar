"""Curadoria do debulhar: mantém 1 frame por cena no acervo; o resto vai para
frames/descartados/ (nada é apagado). Atualiza o sidecar.

  debulhar curar --sidecar _DECUPA/frames/<slug>.json --manter 2,5,8
(--manter = números NNNN dos frames que FICAM)
"""
from __future__ import annotations
import argparse, json, os, re
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sidecar", required=True, help="_DECUPA/frames/<slug>.json")
    ap.add_argument("--manter", required=True, help="números NNNN separados por vírgula")
    a = ap.parse_args()

    sidecar = Path(a.sidecar)
    fdir = sidecar.parent
    manter = {int(x) for x in a.manter.split(",")}
    sc = json.loads(sidecar.read_text(encoding="utf-8"))
    sub = fdir / "descartados"
    novos, desc = {}, dict(sc.get("descartados") or {})
    for nome, t in sc["frames"].items():
        m = re.search(r"_(\d{4})(?:_|\.)", nome)
        if m and int(m.group(1)) in manter:
            novos[nome] = t
        else:
            sub.mkdir(exist_ok=True)
            os.replace(fdir / nome, sub / nome)
            desc[nome] = {"t": t, "motivo": "curadoria: 1 frame por cena"}
    sc["frames"], sc["descartados"], sc["amostra"] = novos, desc, "cenas1f"
    sidecar.write_text(json.dumps(sc, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"mantidos": sorted(novos), "movidos": len(desc)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
