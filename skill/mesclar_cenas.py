"""Mescla cenas nos DADOS da decupagem, para quando o detector partiu um plano contínuo
em dois. O resultado fica como se a decupagem sempre tivesse sido assim: planos juntados,
tudo renumerado (descrições, seções, menções "cena N", panorama), clipes refeitos.
Nenhum texto diz que houve mescla; o registro vai só no HISTORICO.

  debulhar mesclar --decupa PASTA/_DECUPA --mesclas "12-13,24-25"

Números na numeração ATUAL. Faixa A-B junta A até B (A-C com C > B+1 também vale).
Cópia dos planos de antes fica em _DECUPA/cenas/antes_da_mescla/; frames e clipes das
cenas absorvidas vão para descartados/. Imprime o que falta fazer à mão:
  reescrever = cenas cuja descrição e nota agora juntam dois textos (escrever como um só)
  avisos     = menções que ficaram estranhas (ex.: "cenas 12 e 12")
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

PIOR = ["estavel", "media", "tremida"]
EST = {"estavel": "estável", "media": "média", "tremida": "tremida"}
RX_REF = re.compile(r"\b([Cc]enas?) (\d+)((?:(?:, | e | a | ou )\d+)*)")
RX_NOME = re.compile(r"^CENA (\d+) · ([\d.]+)–([\d.]+)s · (.*)$")
RX_NOTA = re.compile(r"^[\d.]+s · ⚡[\d.]+ · \S+ no medidor\.\s*")
AVISO_CURTA = "Com menos de meio segundo, a leitura do medidor é pouco confiável."


def le_faixas(txt: str, total: int) -> list:
    faixas = []
    for parte in txt.replace(" ", "").split(","):
        if not parte:
            continue
        a, _, b = parte.partition("-")
        lo, hi = sorted((int(a), int(b or a)))
        if lo == hi or lo < 1 or hi > total:
            raise SystemExit(f"faixa inválida: {parte} (cenas vão de 1 a {total})")
        faixas.append((lo, hi))
    faixas.sort()
    for (a1, b1), (a2, _) in zip(faixas, faixas[1:]):
        if a2 <= b1:
            raise SystemExit(f"faixas se sobrepõem: {a1}-{b1} e {a2}")
    return faixas


def mapa_novo(faixas: list, total: int) -> dict:
    """número antigo → número novo (absorvida aponta para a que fica)."""
    novo, k = {}, 0
    absorvida = {n: lo for lo, hi in faixas for n in range(lo + 1, hi + 1)}
    for n in range(1, total + 1):
        if n in absorvida:
            novo[n] = novo[absorvida[n]]
        else:
            k += 1
            novo[n] = k
    return novo


def junta(ps: list) -> dict:
    dur = sum(p["dur"] for p in ps)

    def pond(c):
        vs = [(p[c], p["dur"]) for p in ps if p.get(c) is not None]
        d = sum(w for _, w in vs)
        return round(sum(v * w for v, w in vs) / d, 1) if d else None

    ests = [p["estabilidade"] for p in ps if p.get("estabilidade") in PIOR]
    j = dict(ps[0])
    j.update({"out": ps[-1]["out"], "dur": round(dur, 3), "movimento": pond("movimento"),
              "nitidez": pond("nitidez"), "brilho": pond("brilho"),
              "estabilidade": max(ests, key=PIOR.index) if ests else None})
    return j


def remapeia(txt: str, novo: dict, avisos: list) -> str:
    if not isinstance(txt, str) or not txt:
        return txt

    def troca(m):
        nums = re.findall(r"\d+", m.group(2) + m.group(3))
        out = m.group(1) + " " + re.sub(r"\d+", lambda d: str(novo.get(int(d.group()), d.group())),
                                         m.group(2) + m.group(3))
        novos = [novo.get(int(x), int(x)) for x in nums]
        if len(set(novos)) < len(novos):
            avisos.append(f'menção repetida depois da mescla: "{out}" (reescrever o trecho)')
        return out
    return RX_REF.sub(troca, txt)


def junta_desc(ds: list):
    if all(isinstance(d, dict) for d in ds):
        return {k: " ".join(str(d.get(k) or "") for d in ds).strip() for k in ("pt", "en")}
    return " ".join(d.get("pt", "") if isinstance(d, dict) else str(d or "") for d in ds).strip()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--decupa", required=True, help="pasta _DECUPA")
    ap.add_argument("--mesclas", required=True, help='"12-13,24-25" na numeração atual')
    a = ap.parse_args()

    D = Path(a.decupa).resolve()
    cjs = sorted((D / "cenas").glob("*.json"))
    if len(cjs) != 1:
        raise SystemExit(f"esperava 1 arquivo em {D / 'cenas'}, achei {len(cjs)}")
    cj = cjs[0]
    slug = cj.stem
    dados = json.loads(cj.read_text(encoding="utf-8"))
    planos = dados["planos"]
    total = len(planos)
    faixas = le_faixas(a.mesclas, total)
    novo = mapa_novo(faixas, total)
    fica = {lo: hi for lo, hi in faixas}
    absorvidas = {n for lo, hi in faixas for n in range(lo + 1, hi + 1)}
    carimbo = time.strftime("%Y%m%d_%H%M%S")
    avisos, reescrever = [], []

    bak = D / "cenas" / "antes_da_mescla"
    bak.mkdir(parents=True, exist_ok=True)
    shutil.copy2(cj, bak / f"{slug}_{carimbo}.json")

    novos_planos = []
    for i, p in enumerate(planos):
        n = i + 1
        if n in absorvidas:
            continue
        novos_planos.append(junta(planos[i:fica[n]]) if n in fica else p)
    dados["planos"] = novos_planos
    cj.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")

    # descrições
    pd = D / "descricoes.json"
    descs = {e["n"]: e for e in json.loads(pd.read_text(encoding="utf-8"))}
    saem_imgs = [descs[n]["img"] for n in absorvidas if n in descs]
    nd = []
    for n in sorted(descs):
        if n in absorvidas:
            continue
        e = dict(descs[n])
        if n in fica:
            e["desc"] = junta_desc([descs[k]["desc"] for k in range(n, fica[n] + 1) if k in descs])
            reescrever.append(novo[n])
        e["n"] = novo[n]
        if isinstance(e["desc"], dict):
            e["desc"] = {k: remapeia(v, novo, avisos) for k, v in e["desc"].items()}
        else:
            e["desc"] = remapeia(e["desc"], novo, avisos)
        nd.append(e)
    pd.write_text(json.dumps(nd, ensure_ascii=False, indent=1), encoding="utf-8")

    # seções (no debulhar, 1 por cena)
    ps = D / "secoes.json"
    if ps.exists():
        ns = []
        for s in json.loads(ps.read_text(encoding="utf-8")):
            de, ate = s.get("de"), s.get("ate", s.get("de"))
            if de in absorvidas:
                continue
            s = dict(s)
            s["de"], s["ate"] = novo.get(de, de), novo.get(ate, ate)
            m = RX_NOME.match(s.get("nome", ""))
            if m and de in fica:
                p = novos_planos[novo[de] - 1]
                s["nome"] = f"CENA {novo[de]} · {p['in']:.2f}–{p['out']:.2f}s · {m.group(4)}"
                resto = RX_NOTA.sub("", s.get("nota", ""))
                if p["dur"] >= 0.5:
                    resto = resto.replace(AVISO_CURTA, "").strip()
                if p.get("movimento") is not None and p.get("estabilidade"):
                    s["nota"] = (f"{p['dur']:.2f}s · ⚡{p['movimento']:g} · "
                                 f"{EST[p['estabilidade']]} no medidor. {resto}").strip()
            elif m:
                s["nome"] = f"CENA {novo[int(m.group(1))]} · {m.group(2)}–{m.group(3)}s · {m.group(4)}"
            for k in ("nota", "eyebrow"):
                s[k] = remapeia(s.get(k, ""), novo, avisos)
            ns.append(s)
        ps.write_text(json.dumps(ns, ensure_ascii=False, indent=1), encoding="utf-8")

    # panorama
    pp = D / "panorama.txt"
    if pp.exists():
        t = remapeia(pp.read_text(encoding="utf-8"), novo, avisos)
        t = re.sub(rf"\b{total} (cenas|planos|takes)\b", rf"{len(novos_planos)} \1", t)
        pp.write_text(t, encoding="utf-8")

    # frames das cenas absorvidas → descartados
    sc = D / "frames" / f"{slug}.json"
    if sc.exists() and saem_imgs:
        side = json.loads(sc.read_text(encoding="utf-8"))
        sub = D / "frames" / "descartados"
        sub.mkdir(exist_ok=True)
        for nome in saem_imgs:
            if nome in side.get("frames", {}):
                t = side["frames"].pop(nome)
                if (D / "frames" / nome).exists():
                    os.replace(D / "frames" / nome, sub / nome)
                side.setdefault("descartados", {})[nome] = {"t": t, "motivo": "mescla de cenas"}
        sc.write_text(json.dumps(side, ensure_ascii=False, indent=2), encoding="utf-8")

    # clipes: guarda os velhos e refaz pelos planos novos
    clipes = D / "clipes"
    if clipes.exists():
        guarda = clipes / "descartados" / f"antes_da_mescla_{carimbo}"
        guarda.mkdir(parents=True, exist_ok=True)
        for f in list(clipes.glob(f"{slug}_cena_*.mp4")) + [clipes / "clipes.json"]:
            if f.exists():
                os.replace(f, guarda / f.name)
        r = subprocess.run([sys.executable, str(Path(__file__).with_name("extrair_clipes.py")),
                            "--cenas", str(cj)], capture_output=True, text=True)
        if r.returncode:
            avisos.append("extrair_clipes falhou: " + (r.stderr or r.stdout)[-300:])

    print(json.dumps({"cenas_antes": total, "cenas_agora": len(novos_planos),
                      "mapa": {str(k): v for k, v in novo.items() if k != v},
                      "reescrever": reescrever, "avisos": avisos,
                      "falta": "reescrever desc e nota das cenas em 'reescrever' como um texto só, "
                               "atualizar o total em --meta e refazer o catálogo"},
                     ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
