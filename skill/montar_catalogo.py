#!/usr/bin/env python3
"""Monta o catálogo HTML da decupagem, take a take: miniatura em base64 + timecode +
descrição, com seções (eyebrow + título + faixa de tc + nota) e selos por take.
O arquivo sai autocontido: abre em qualquer navegador, sem internet.

Só precisa de opencv (cv2). O TEMA é dado, não código: o embutido `generico` ou o
caminho de um JSON com as mesmas chaves (pode ser parcial).

Uso mínimo:
  debulhar catalogo --descricoes descricoes.json --frames pasta_frames/ \
      --titulo "Meu vídeo" --tema tema.json

Formatos aceitos em --descricoes: JSON (lista) ou JSONL, itens {n, t, img, desc}.
`desc` pode ser string ou {"pt": ..., "en": ...} (bilíngue).

--mesclar (opcional): barra "Mesclar cenas" no topo. Mesclar junta os takes como se a
decupagem sempre tivesse sido assim (renumera títulos, #N, menções "cena N" e totais; nada
indica a mescla), Desfazer volta, a memória do navegador guarda, Salvar HTML baixa a página
limpa com o mesmo nome.

--clipes PASTA (opcional): pasta com clipes.json {"n": "arquivo.mp4"} (saída do
`debulhar clipes`). O take com clipe mostra a cena em loop, mudo, no lugar da
miniatura; o frame vira capa (poster) e continua aparecendo se o vídeo não tocar.
Só toca o que está na tela; clique pausa. Sem --clipes, usa a pasta `clipes` ao lado da de
frames. Cena sem clipe interrompe a montagem; --sem-clipes faz o catálogo só com miniaturas.
"""
from __future__ import annotations
import argparse
import base64
import hashlib
import html
import json
import re
import sys
from pathlib import Path

TEMAS = {
    "generico": {
        "bg": "#0b0f14", "fg": "#e8eef5", "mut": "#8aa0b0", "ac": "#7B61FF",
        "card": "#121822", "borda": "#1e2a38", "hbg": "#0b0f14", "hfg": "#e8eef5",
        "notabg": "#121822",
        "serif": "-apple-system,system-ui,sans-serif",
        "sans": "-apple-system,system-ui,sans-serif", "ribbon": False,
    },
    "claro": {
        "bg": "#ffffff", "fg": "#1d2433", "mut": "#8a93a6", "ac": "#c2410c",
        "card": "#ffffff", "borda": "#e3e6ec", "hbg": "#1d2433", "hfg": "#ffffff",
        "notabg": "#f6f7f9", "notafg": "#1d2433",
        "serif": "Georgia,'Times New Roman',serif",
        "sans": "'Helvetica Neue',system-ui,Arial,sans-serif", "ribbon": False,
    },
}



def _lum(cor: str):
    """Luminância relativa (WCAG) de #rgb/#rrggbb; None se não der para ler a cor."""
    c = str(cor or "").strip().lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    if len(c) != 6:
        return None
    try:
        r, g, b = (int(c[i:i + 2], 16) / 255 for i in (0, 2, 4))
    except ValueError:
        return None
    f = lambda v: v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def texto_sobre(fundo: str, preferida: str = "", minimo: float = 4.5) -> str:
    """Cor de texto legível sobre `fundo`: a preferida se tiver contraste >= `minimo`:1,
    senão branco ou quase preto, o que contrastar mais."""
    lf = _lum(fundo)
    if lf is None:
        return preferida or "inherit"
    razao = lambda lt: (max(lf, lt) + 0.05) / (min(lf, lt) + 0.05)
    lp = _lum(preferida)
    if lp is not None and razao(lp) >= minimo:
        return preferida
    return "#ffffff" if razao(1.0) >= razao(_lum("#111111")) else "#111111"

def fmt_tc(seg) -> str:
    """segundos -> 'M:SS'."""
    if not isinstance(seg, (int, float)):
        return ""
    seg = max(0, int(round(seg)))
    return f"{seg // 60}:{seg % 60:02d}"


def esc(s) -> str:
    return html.escape("" if s is None else str(s))


def thumb_b64(path: Path, px: int, q: int) -> tuple:
    """(data-URI base64, retrato?) do thumbnail JPEG (lado maior=px). ('', False) se ilegível."""
    import cv2
    img = cv2.imread(str(path))
    if img is None:
        return "", False
    h, w = img.shape[:2]
    s = px / max(h, w)
    img = cv2.resize(img, (max(1, int(w * s)), max(1, int(h * s))))
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, q])
    if not ok:
        return "", False
    return "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode(), h > w


def mp4_b64(path: Path) -> str:
    """base64 cru do MP4 ('' se faltar). Vai num data-attribute e o JS monta um Blob:
    data: URI direto em <video> falha no Safari do iPhone."""
    try:
        return base64.b64encode(path.read_bytes()).decode()
    except OSError:
        return ""


# Clipe vira Blob só quando chega perto da tela; sai da tela, pausa. ligaClipes() é global
# porque a mescla recria o corpo da página e precisa religar os vídeos novos.
JS_CLIPES = """<script>(()=>{
const vis=new Set();let aviso=null;
const prepara=v=>{if(!v.src){const b=atob(v.dataset.mp4),u=new Uint8Array(b.length);
for(let i=0;i<b.length;i++)u[i]=b.charCodeAt(i);
v.src=URL.createObjectURL(new Blob([u],{type:'video/mp4'}));}v.muted=true;};
const liga=v=>{prepara(v);v.play().catch(e=>{if(e.name==='NotAllowedError')pede();});};
/* pouca energia (iPhone e Mac): o Safari so toca depois de um toque, e a licenca vale por video */
const pede=()=>{if(aviso)return;aviso=document.createElement('div');aviso.textContent='Toque para ligar os clipes';
aviso.setAttribute('role','status');
aviso.style.cssText='position:fixed;left:50%;bottom:24px;transform:translateX(-50%);z-index:99;background:#111;color:#fff;font:600 15px/1.2 system-ui,sans-serif;padding:14px 20px;border-radius:999px;box-shadow:0 2px 12px #0006;white-space:nowrap;cursor:pointer';
document.body.appendChild(aviso);};
document.addEventListener('click',e=>{if(!aviso)return;aviso.remove();aviso=null;
document.querySelectorAll('video.clip').forEach(v=>{if(v===e.target)return;prepara(v);v.play().catch(()=>{});if(!vis.has(v))v.pause();});},true);
const io='IntersectionObserver' in window?new IntersectionObserver(es=>es.forEach(e=>{const v=e.target;
if(e.isIntersecting){vis.add(v);liga(v);}else{vis.delete(v);if(v.src)v.pause();}}),{rootMargin:'150px'}):null;
window.ligaClipes=()=>document.querySelectorAll('video.clip:not([data-ok])').forEach(v=>{
v.dataset.ok='1';v.addEventListener('click',()=>v.paused?v.play():v.pause());
if(io)io.observe(v);else{vis.add(v);liga(v);}});
window.ligaClipes();})();</script>"""

RX_REF = re.compile(r"\b([Cc]enas?) (\d+)((?:(?:, | e | a | ou )\d+)*)")


def marca_refs(html_txt: str) -> str:
    """'cena 20', 'cenas 8 a 14' em texto já escapado → números em <span class=ref>, para a
    mescla renumerar as menções. Só para trechos de texto (nunca atributo)."""
    def troca(m):
        nums = re.sub(r"\d+", lambda d: f'<span class="ref" data-n="{d.group()}">{d.group()}</span>',
                      m.group(2) + m.group(3))
        return f"{m.group(1)} {nums}"
    return RX_REF.sub(troca, html_txt)


def marca_contagens(html_txt: str, n_takes: int, n_secoes: int) -> str:
    """'29 cenas/planos/takes' (= total de takes) e '29 seções' viram spans que a mescla
    recalcula. Número que não bate com o total fica como está."""
    html_txt = re.sub(r"\b(\d+) (takes|cenas|planos)\b",
                      lambda m: (f'<span class="n-takes">{m.group(1)}</span> {m.group(2)}'
                                 if int(m.group(1)) == n_takes else m.group(0)), html_txt)
    return re.sub(r"\b(\d+) seções\b",
                  lambda m: (f'<span class="n-secoes">{m.group(1)}</span> seções'
                             if int(m.group(1)) == n_secoes else m.group(0)), html_txt)


def barra_mesclar(ident: str) -> str:
    """Barra fixa no topo: [ ] Mesclar cenas · Mesclar marcadas · Desfazer · Salvar HTML.
    Ligada, cada cena ganha uma caixinha; um clique junta todos os grupos de cenas vizinhas
    marcadas. `ident` separa a memória do navegador de cada versão do arquivo."""
    return ('<div class="mesclar"><label><input type="checkbox" id="mx-liga"> Mesclar cenas</label>'
            '<span id="mx-painel" hidden>marque as cenas que viram uma só '
            '<button type="button" id="mx-ok">Mesclar marcadas</button> <span id="mx-info"></span></span>'
            '<button type="button" id="mx-desfazer" hidden>Desfazer</button>'
            '<button type="button" id="mx-salvar" hidden>Salvar HTML</button></div>'
            f'<script type="application/json" id="mesclas-estado">{{"id":"{ident}"}}</script>')


# Mescla takes no próprio HTML como se a decupagem sempre tivesse sido assim: o take de menor
# número fica (com o clipe dele) e absorve a descrição dos outros numa frase só; seção no
# formato do debulhar ("CENA N · in–out s · título") ganha o intervalo somado e a nota
# "<dur>s. ..." a duração somada; tudo depois renumera
# (títulos, #N, menções "cena N", totais). Nenhum registro da mescla aparece na página.
# Estado = lista de mesclas na numeração do momento, guardada no navegador; cada mudança
# restaura o original e reaplica a lista (Desfazer = tira a última). Salvar HTML grava a
# página como está, com identidade nova: abre limpa, sem mesclas pendentes.
JS_MESCLAR = r"""<script>(()=>{
const $=(s,r=document)=>r.querySelector(s),$$=(s,r=document)=>[...r.querySelectorAll(s)];
const corpo=$('#corpo'),meta=$('.hd .meta');if(!corpo)return;
const limpa=h=>h.replace(/ data-ok="1"/g,'').replace(/ src="blob:[^"]*"/g,'');
const original={corpo:limpa(corpo.innerHTML),meta:meta?meta.innerHTML:''};
const est=JSON.parse($('#mesclas-estado').textContent||'{}');
const CHAVE='mesclas:'+location.pathname+':'+(est.id||'');
let ops=[];try{ops=JSON.parse(localStorage.getItem(CHAVE)||'[]')}catch(e){}
if(!Array.isArray(ops))ops=[];
const RX_H2=/^CENA (\d+) · ([\d.]+)–([\d.]+)s · (.*)$/;
const RX_NOTA=/^([\d.]+)s\.\s*/;
const seqN=n=>$('.seq[data-n="'+n+'"]',corpo);
const texto=cap=>$$('p',cap).find(p=>!p.classList.contains('en'));
function mescla(lo,hi){
  const fica=seqN(lo);if(!fica||hi<=lo)return;
  const capF=$('.cap',fica),ptF=texto(capF),enF=$('p.en',capF);
  const secF=fica.closest('.sec'),h2F=secF&&$('h2',secF),mF=h2F&&RX_H2.exec(h2F.textContent);
  const notaF=secF&&$('.nota',secF);const durs=[];let fim=null;
  const leNota=nt=>{const m=nt&&RX_NOTA.exec(nt.textContent);if(m)durs.push(+m[1]);return m};
  const mNF=leNota(notaF);const tags=new Set($$('.tag',capF).map(t=>t.textContent));
  for(let k=lo+1;k<=hi;k++){const s=seqN(k);if(!s)continue;const cap=$('.cap',s);
    const pt=texto(cap),en=$('p.en',cap);
    if(pt&&ptF)ptF.innerHTML+=' '+pt.innerHTML;if(en&&enF)enF.innerHTML+=' '+en.innerHTML;
    $$('.tag',cap).forEach(t=>{if(!tags.has(t.textContent)){tags.add(t.textContent);capF.insertBefore(t.cloneNode(true),ptF)}});
    const sec=s.closest('.sec');s.remove();
    if(sec&&sec!==secF){const h=$('h2',sec),m=h&&RX_H2.exec(h.textContent);if(m)fim=m[3];
      leNota($('.nota',sec));if(!$('.seq',sec))sec.remove()}}
  if(mF&&fim)h2F.textContent='CENA '+lo+' · '+mF[2]+'–'+fim+'s · '+mF[4];
  if(mNF&&durs.length>1){const D=durs.reduce((a,b)=>a+b,0);
    notaF.innerHTML=D.toFixed(2)+'s. '+notaF.innerHTML.replace(RX_NOTA,'')}
  const d=hi-lo,novo=n=>n<=lo?n:(n<=hi?lo:n-d);
  $$('.seq',corpo).forEach(s=>{const n=+s.dataset.n;if(n>hi){s.dataset.n=n-d;const b=$('.cap b',s);
    if(b)b.textContent=b.textContent.replace(/#\d+\s*$/,'#'+(n-d))}});
  $$('.sec h2',corpo).forEach(h=>{h.textContent=h.textContent.replace(/^CENA (\d+)/,(x,n)=>'CENA '+novo(+n))});
  $$('.ref',corpo).forEach(r=>{const n=novo(+r.dataset.n);r.dataset.n=n;r.textContent=n})}
const info=$('#mx-info');
const conta=()=>{const n=$$('.mx-sel input:checked',corpo).length;info.textContent=n?n+(n>1?' marcadas':' marcada'):''};
const marca=()=>{const on=$('#mx-liga').checked;$('#mx-painel').hidden=!on;
  $$('.seq',corpo).forEach(s=>{let c=$('.mx-sel',s);
    if(on&&!c){c=document.createElement('label');c.className='mx-sel';c.innerHTML='<input type="checkbox"> juntar';$('.cap',s).prepend(c)}
    if(!on&&c)c.remove()});conta()};
corpo.addEventListener('change',e=>{if(e.target.closest('.mx-sel'))conta()});
const refaz=()=>{corpo.innerHTML=original.corpo;if(meta)meta.innerHTML=original.meta;
  ops.forEach(op=>(Array.isArray(op[0])?op:[op]).forEach(([a,b])=>mescla(a,b)));
  const nt=$$('.seq',corpo).length,nsec=$$('.sec',corpo).length;
  $$('.n-takes').forEach(x=>x.textContent=nt);$$('.n-secoes').forEach(x=>x.textContent=nsec);
  $$('.sec',corpo).forEach(s=>{const m=$('.secmeta',s);if(m)m.textContent=m.textContent.replace(/\d+ takes$/,$$('.seq',s).length+' takes')});
  marca();if(window.ligaClipes)window.ligaClipes();
  $('#mx-desfazer').hidden=$('#mx-salvar').hidden=!ops.length;
  try{localStorage.setItem(CHAVE,JSON.stringify(ops))}catch(e){}};
$('#mx-liga').onchange=marca;
// grupos de vizinhas marcadas; do último para o primeiro, para a numeração dos de cima não mudar
$('#mx-ok').onclick=()=>{const ns=$$('.seq',corpo).filter(s=>$('.mx-sel input:checked',s)).map(s=>+s.dataset.n).sort((a,b)=>a-b);
  const g=[];ns.forEach(n=>{const u=g[g.length-1];if(u&&n===u[1]+1)u[1]=n;else g.push([n,n])});
  const pares=g.filter(([a,b])=>b>a).reverse();
  if(!pares.length){info.textContent='marque duas ou mais cenas vizinhas';return}
  ops.push(pares);refaz()};
$('#mx-desfazer').onclick=()=>{ops.pop();refaz()};
$('#mx-salvar').onclick=()=>{const c=document.documentElement.cloneNode(true);
  $$('.mx-sel',c).forEach(x=>x.remove());$('#mx-info',c).textContent='';
  $('#corpo',c).innerHTML=limpa($('#corpo',c).innerHTML);
  $('#mesclas-estado',c).textContent=JSON.stringify({id:Date.now().toString(36)+Math.random().toString(36).slice(2,8)});
  $('#mx-liga',c).removeAttribute('checked');
  $('#mx-painel',c).hidden=true;$('#mx-desfazer',c).hidden=true;$('#mx-salvar',c).hidden=true;
  const a=document.createElement('a');
  a.href=URL.createObjectURL(new Blob(['<!doctype html>'+c.outerHTML],{type:'text/html'}));
  a.download=decodeURIComponent(location.pathname.split('/').pop()||'resumo.html');
  document.body.appendChild(a);a.click();a.remove()};
refaz();})();</script>"""


def carregar_tema(ref: str) -> dict:
    if ref in TEMAS:
        return TEMAS[ref]
    tema = dict(TEMAS["generico"])          # JSON de cliente pode ser parcial
    tema.update(json.loads(Path(ref).read_text(encoding="utf-8")))
    return tema


def carregar_descricoes(path: Path) -> list:
    txt = path.read_text(encoding="utf-8").strip()
    if txt.startswith("["):
        dados = json.loads(txt)
    else:                                    # JSONL
        dados = [json.loads(l) for l in txt.splitlines() if l.strip()]
    return sorted(dados, key=lambda e: e.get("n", 0))


def bloco_desc(desc) -> str:
    """desc string -> <p>; desc {pt,en} -> <p> + <p class=en>."""
    if isinstance(desc, dict):
        pt = f"<p>{esc(desc.get('pt'))}</p>"
        en = f"<p class=\"en\">{esc(desc.get('en'))}</p>" if desc.get("en") else ""
        return pt + en
    return f"<p>{esc(desc)}</p>"


def render_tags(tags: list) -> str:
    """Tag começando com ★ vira destaque (celeb); as demais são neutras."""
    partes = []
    for t in tags:
        cls = "tag celeb" if str(t).startswith("★") else "tag"
        partes.append(f'<span class="{cls}">{esc(t)}</span>')
    return "".join(partes)


def abre_secao(sec: dict, entradas: list, mr=lambda x: x) -> str:
    """Cabeçalho editorial da seção: eyebrow + título + faixa tc/contagem + nota.
    `mr` marca as menções a cenas (só com --mesclar)."""
    de, ate = sec.get("de"), sec.get("ate")
    dentro = [e for e in entradas if de <= e.get("n", 0) <= (ate if ate is not None else 10**9)]
    tcs = [e.get("t") for e in dentro if isinstance(e.get("t"), (int, float))]
    faixa = f"{fmt_tc(min(tcs))}–{fmt_tc(max(tcs))} · " if tcs else ""
    eyebrow = f'<div class="eyebrow">{mr(esc(sec.get("eyebrow")))}</div>' if sec.get("eyebrow") else ""
    nota = f'<p class="nota">{mr(esc(sec.get("nota")))}</p>' if sec.get("nota") else ""
    return (f'<div class="sec">{eyebrow}<h2>{esc(sec["nome"])}</h2>'
            f'<div class="secmeta">{faixa}{len(dentro)} takes</div>{nota}')


def acha_clipes(frames: Path, pedido, entradas: list) -> tuple:
    """(pasta, {n: arquivo}, [n sem clipe]). Sem `pedido`, procura a pasta `clipes` ao lado
    da pasta de frames: o loop é o padrão, não depende de lembrar da opção."""
    pasta = Path(pedido) if pedido else frames.resolve().parent / "clipes"
    indice = pasta / "clipes.json"
    if not pedido and not indice.is_file():
        return None, {}, [e.get("n") for e in entradas]
    clipes = json.loads(indice.read_text(encoding="utf-8"))
    falta = [e.get("n") for e in entradas
             if not clipes.get(str(e.get("n")))
             or not (pasta / clipes[str(e.get("n"))]).is_file()]
    return pasta, clipes, falta


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--descricoes", required=True, help="JSON/JSONL [{n,t,img,desc}]")
    ap.add_argument("--frames", required=True, help="pasta com os JPGs referidos em img")
    ap.add_argument("--titulo", required=True)
    ap.add_argument("--tema", default="generico",
                    help="nome embutido (generico, claro) OU caminho de um tema.json")
    ap.add_argument("--saida", default=None, help="padrão: resumo.html ao lado das descrições")
    ap.add_argument("--eyebrow", default="Decupagem cena a cena")
    ap.add_argument("--meta", default="", help="linha extra sob o título (fonte, duração…)")
    ap.add_argument("--panorama", default="", help="parágrafo de abertura (opcional)")
    ap.add_argument("--secoes", default=None,
                    help="JSON [{eyebrow, nome, de, ate, nota}]: capítulos por faixa de n")
    ap.add_argument("--selos", default=None,
                    help='JSON {"14": ["★ destaque"], "3": ["cartela · logo"]}: selos por n; '
                         "★ = destaque; selo com 'vertical' força a miniatura 9:16")
    ap.add_argument("--thumb-px", type=int, default=200)
    ap.add_argument("--thumb-q", type=int, default=70)
    ap.add_argument("--clipes", default=None,
                    help='pasta com clipes.json {"n": "arquivo.mp4"}: take vira clipe em loop '
                         '(padrão: a pasta clipes ao lado de --frames)')
    ap.add_argument("--sem-clipes", action="store_true",
                    help="só miniaturas paradas (use apenas se a pessoa pedir)")
    ap.add_argument("--categoria", default="", help="categoria na biblioteca (não troca a que já existir)")
    ap.add_argument("--capa", type=int, default=0, help="cena que vira capa na biblioteca (padrão: a 1ª)")
    ap.add_argument("--fora-da-biblioteca", action="store_true", help="não guarda na biblioteca")
    ap.add_argument("--mesclar", action="store_true",
                    help="barra para mesclar takes no próprio HTML: renumera tudo, sem deixar "
                         "registro; desfaz; guarda no navegador; Salvar HTML baixa a versão limpa")
    a = ap.parse_args()
    mesclar = a.mesclar
    mr = marca_refs if mesclar else (lambda x: x)

    frames = Path(a.frames)
    tema = carregar_tema(a.tema)
    entradas = carregar_descricoes(Path(a.descricoes))
    secoes = json.loads(Path(a.secoes).read_text(encoding="utf-8")) if a.secoes else []
    selos = json.loads(Path(a.selos).read_text(encoding="utf-8")) if a.selos else {}
    inicio_secao = {s["de"]: s for s in secoes}
    pasta_clipes, clipes = None, {}
    if not a.sem_clipes:
        pasta_clipes, clipes, falta = acha_clipes(frames, a.clipes, entradas)
        if falta:
            print("ERRO: sem clipe em loop nas cenas " + ", ".join(map(str, falta))
                  + ". Rode `debulhar clipes` de novo, ou use --sem-clipes se a pessoa pediu "
                  "o catálogo parado.", file=sys.stderr)
            return 1

    corpo, sem_img, aberta, n_clipes = [], 0, False, 0
    for e in entradas:
        n = e.get("n")
        sec = inicio_secao.get(n)
        if sec:
            if aberta:
                corpo.append("</div>")
            corpo.append(abre_secao(sec, entradas, mr))
            aberta = True
        tags = [str(t) for t in selos.get(str(n), [])]
        t64, retrato = thumb_b64(frames / str(e.get("img", "")), a.thumb_px, a.thumb_q)
        vert = retrato or any("vertical" in t.lower() for t in tags)
        if not t64:
            sem_img += 1
        cls = ' class="vert"' if vert else ""
        img = f'<img src="{t64}"{cls} loading="lazy">' if t64 else '<div class="semimg">sem imagem</div>'
        m64 = mp4_b64(pasta_clipes / clipes[str(n)]) if str(n) in clipes else ""
        if m64:
            n_clipes += 1
            vcls = "clip vert" if vert else "clip"
            img = (f'<video class="{vcls}" poster="{t64}" data-mp4="{m64}" muted loop playsinline '
                   f'preload="none" title="clique pausa"></video>')
        corpo.append(
            f'<div class="seq" data-n="{esc(n)}">{img}<div class="cap">'
            f'<b>{fmt_tc(e.get("t"))} · #{n}</b>{render_tags(tags)}{mr(bloco_desc(e.get("desc")))}</div></div>')
    if aberta:
        corpo.append("</div>")

    ident = hashlib.sha1((a.titulo + json.dumps(entradas, ensure_ascii=False)
                          + json.dumps(secoes, ensure_ascii=False)).encode()).hexdigest()[:12]
    rib = (f'<svg class="rib" width="22" height="34" viewBox="0 0 22 34" aria-hidden="true">'
           f'<path d="M0 0h22v34l-11-8-11 8z" fill="{tema["ac"]}"/></svg>') if tema.get("ribbon") else ""
    pan_txt = esc(a.panorama)
    if mesclar:
        pan_txt = marca_contagens(marca_refs(pan_txt), len(entradas), len(secoes))
    pan = f'<div class="pan"><div class="eyebrow">Panorama</div><p>{pan_txt}</p></div>' if a.panorama else ""
    dur = fmt_tc(entradas[-1].get("t")) if entradas else ""
    meta = " · ".join(x for x in [
        f"{len(entradas)} takes", f"{len(secoes)} seções" if secoes else "",
        f"duração {dur}" if dur else "", a.meta] if x)

    doc = f"""<!doctype html><html lang="pt"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(a.titulo)}</title>
<style>
:root{{--bg:{tema['bg']};--fg:{texto_sobre(tema['bg'], tema['fg'])};--mut:{texto_sobre(tema['bg'], tema['mut'], 3)};--ac:{tema['ac']};--act:{texto_sobre(tema['bg'], tema['ac'], 3)};--onac:{texto_sobre(tema['ac'], '#ffffff')};--bd:{tema['borda']}}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--bg);color:var(--fg);font:16px/1.6 {tema['serif']}}}
.hd{{background:{tema['hbg']};color:{texto_sobre(tema['hbg'], tema['hfg'])};padding:48px 40px 40px;text-align:center}}
.rib{{display:block;margin:0 auto 18px}}
.eyebrow{{font:600 12px/1 {tema['sans']};letter-spacing:.16em;text-transform:uppercase;opacity:.85}}
.hd h1{{margin:10px 0 6px;font:400 40px/1.1 {tema['serif']}}}
.hd .meta{{font:600 12px/1.5 {tema['sans']};letter-spacing:.08em;text-transform:uppercase;opacity:.7}}
.wrap{{max-width:880px;margin:0 auto;padding:32px 40px 56px}}
.pan{{border-top:1px solid var(--bd);padding:22px 0}}
.pan .eyebrow{{color:var(--act);opacity:1;margin-bottom:8px}}
.pan p{{margin:0;max-width:76ch}}
.sec{{margin-top:36px}}
.sec .eyebrow{{color:var(--act);opacity:1}}
.sec h2{{margin:4px 0 2px;font:400 28px/1.15 {tema['serif']}}}
.secmeta{{font:600 12px/1 {tema['sans']};color:var(--mut);letter-spacing:.08em;text-transform:uppercase;margin-bottom:10px}}
.nota{{margin:0 0 14px;padding:12px 16px;border-left:3px solid var(--ac);background:{tema['notabg']};color:{texto_sobre(tema['notabg'], tema.get('notafg', ''))};max-width:76ch}}
.seq{{display:flex;gap:18px;padding:14px 0;border-top:1px solid var(--bd)}}
.seq img,.seq video,.seq .semimg{{flex:0 0 {a.thumb_px}px;width:{a.thumb_px}px;aspect-ratio:16/9;object-fit:cover;border-radius:8px;background:var(--bd);display:block}}
.seq img.vert,.seq video.vert{{flex:0 0 {int(a.thumb_px * 0.56)}px;width:{int(a.thumb_px * 0.56)}px;aspect-ratio:9/16}}
.seq video{{cursor:pointer}}
.seq .semimg{{display:flex;align-items:center;justify-content:center;color:var(--mut)}}
.seq .cap{{flex:1;min-width:0}}
.seq .cap b{{font:600 13px/1 {tema['sans']};color:var(--act);letter-spacing:.06em;display:inline-block;margin-bottom:6px}}
.tag{{font:600 10px/1 {tema['sans']};letter-spacing:.06em;text-transform:uppercase;color:{texto_sobre(tema['notabg'], tema.get('notafg', ''))};background:{tema['notabg']};border:1px solid var(--bd);border-radius:99px;padding:3px 8px;margin-left:8px;vertical-align:1px}}
.tag.celeb{{color:var(--onac);background:var(--ac);border-color:var(--ac)}}
.seq .cap p{{margin:0;max-width:62ch}}
.seq .en{{color:var(--mut);font-size:14px;margin-top:.4em}}
@media(max-width:640px){{.seq{{flex-direction:column}}.seq img,.seq video{{width:100%;flex-basis:auto}}.seq img.vert,.seq video.vert{{width:56%}}.wrap{{padding:24px 18px 40px}}}}
[hidden]{{display:none!important}}
.mesclar{{position:sticky;top:0;z-index:5;background:var(--bg);border-bottom:1px solid var(--bd);padding:10px 0;margin-bottom:8px;display:flex;flex-wrap:wrap;gap:8px 12px;align-items:center;font:600 13px/1.4 {tema['sans']}}}
.mesclar label{{cursor:pointer}}
.mesclar select,.mesclar button{{font:inherit;padding:4px 8px;border:1px solid var(--bd);border-radius:6px;background:{tema['card']};color:{texto_sobre(tema['card'], tema['fg'])};cursor:pointer}}
#mx-ok,#mx-salvar{{background:var(--ac);border-color:var(--ac);color:var(--onac)}}
#mx-info{{color:var(--mut);font-weight:400}}
.mx-sel{{display:flex;align-items:center;gap:6px;width:max-content;margin-bottom:6px;padding:3px 10px;border:1px solid var(--ac);border-radius:99px;font:600 12px/1.4 {tema['sans']};color:var(--act);cursor:pointer}}
.mx-sel:has(input:checked){{background:var(--ac);color:var(--onac)}}
</style>
<div class="hd">{rib}<div class="eyebrow">{esc(a.eyebrow)}</div>
<h1>{esc(a.titulo)}</h1>
<div class="meta">{marca_contagens(esc(meta), len(entradas), len(secoes)) if mesclar else esc(meta)}</div></div>
<div class="wrap">{barra_mesclar(ident) if mesclar else ''}<div id="corpo">{pan}{''.join(corpo)}</div></div>{JS_CLIPES if n_clipes else ''}{JS_MESCLAR if mesclar else ''}</html>"""

    saida = Path(a.saida) if a.saida else Path(a.descricoes).parent / "resumo.html"
    saida.write_text(doc, encoding="utf-8")
    aviso = f" (ATENÇÃO: {sem_img} sem imagem)" if sem_img else ""
    if pasta_clipes:
        aviso += f", {n_clipes} clipes"
    print(f"OK {saida}: {len(entradas)} takes, {len(secoes)} seções{aviso}")
    if not a.fora_da_biblioteca:
        try:                                 # o catálogo já está pronto: falha aqui só avisa
            import biblioteca
            it = biblioteca.registrar(saida, Path(a.descricoes).resolve().parent, a.categoria, a.capa)
            print(f"na biblioteca: {it['id']} (abra com `debulhar painel`)")
        except (Exception, SystemExit) as e:
            print(f"AVISO: não entrou na biblioteca: {e}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
