#!/usr/bin/env python3
"""Biblioteca do debulhar: guarda cada catálogo montado e abre o painel para voltar neles,
com categoria, coleções, favorito e nota.

  debulhar biblioteca registrar --catalogo X.html --decupa PASTA/_DECUPA [--categoria C] [--capa N]
  debulhar biblioteca importar PASTA        acha catálogos antigos dentro da pasta
  debulhar biblioteca listar                itens, categorias e coleções em JSON
  debulhar biblioteca organizar --id ID [--categoria C] [--colecao NOME ...]
  debulhar painel [--sem-abrir | --parar]   abre o painel no navegador

Tudo fica em ~/.debulhar (ou na pasta da variável DEBULHAR_BIBLIOTECA), fora da skill: a
atualização não encosta. O catálogo é copiado para lá, então continua abrindo mesmo que a
pasta original mude de lugar. O painel só atende este computador (127.0.0.1).
Só usa a biblioteca padrão do Python.
"""
from __future__ import annotations
import argparse
import contextlib
import hashlib
import html
import json
import os
import re
import shutil
import socketserver
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

AQUI = Path(__file__).resolve().parent
PORTA = 4848
RX_URL = re.compile(r"(?:https?://)?(?:www\.)?(?:instagram\.com|tiktok\.com|youtube\.com|youtu\.be|vimeo\.com)"
                    r"/[^\s·<>\"']+", re.I)
RX_NOME = re.compile(r"^CENA \d+ · ([\d.]+)–([\d.]+)s · (.*)$")


def base() -> Path:
    return Path(os.environ.get("DEBULHAR_BIBLIOTECA") or Path.home() / ".debulhar")


# ---------- dados ----------

def vazio() -> dict:
    return {"versao": 1, "itens": [], "colecoes": []}


def insiste(f):
    """No Windows, trocar ou ler um arquivo que outro processo tem aberto dá erro por um instante."""
    for _ in range(20):
        try:
            return f()
        except PermissionError:
            time.sleep(0.05)
    return f()


def ler() -> dict:
    """Arquivo estragado levanta erro em vez de virar biblioteca vazia (gravar por cima
    apagaria a organização da pessoa)."""
    arq = base() / "biblioteca.json"
    if not arq.exists():
        return vazio()
    d = json.loads(insiste(lambda: arq.read_text(encoding="utf-8")))
    if not isinstance(d, dict) or not isinstance(d.get("itens"), list) or not isinstance(d.get("colecoes"), list):
        raise ValueError(f"{arq} não está no formato da biblioteca")
    if d.get("versao") != 1:
        raise ValueError("biblioteca gravada por uma versão mais nova do debulhar: atualize a skill")
    return d


@contextlib.contextmanager
def editar():
    """Lê, deixa mexer e grava de uma vez, com trava entre processos (painel e comando)."""
    b = base()
    b.mkdir(parents=True, exist_ok=True)
    trava, limite = b / ".trava", time.time() + 8
    while True:
        try:
            os.close(os.open(trava, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            break
        except (FileExistsError, PermissionError):
            with contextlib.suppress(OSError):
                if time.time() - trava.stat().st_mtime > 30:    # dono morreu no meio
                    trava.unlink()
                    continue
            if time.time() > limite:
                raise SystemExit(f"a biblioteca está em uso (trava em {trava})")
            time.sleep(0.05)
    try:
        d = ler()
        yield d
        arq, novo = b / "biblioteca.json", b / "biblioteca.json.novo"
        novo.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        if arq.exists():
            shutil.copy2(arq, b / "biblioteca.json.anterior")
        insiste(lambda: os.replace(novo, arq))
    finally:
        with contextlib.suppress(OSError):
            trava.unlink()


def limpo(s, maximo: int = 80) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()[:maximo]


def mesmo_nome(lista: list, nome: str) -> str:
    """O nome como já existe na lista, sem diferenciar maiúsculas; senão, o próprio."""
    return next((x for x in lista if x.casefold() == nome.casefold()), nome)


def categorias(d: dict) -> list:
    return sorted({i["categoria"] for i in d["itens"] if i.get("categoria") and not i.get("fora")},
                  key=str.casefold)


def acha(d: dict, ident: str) -> dict:
    for i in d["itens"]:
        if i["id"] == ident:
            return i
    raise KeyError("item não encontrado")


def aplica(d: dict, item: dict, mud: dict) -> None:
    """Mudanças vindas do painel ou do comando; chave que não é da pessoa é ignorada."""
    if "titulo" in mud and limpo(mud["titulo"], 160):
        item["titulo"], item["titulo_editado"] = limpo(mud["titulo"], 160), True
    if "categoria" in mud:
        item["categoria"] = mesmo_nome(categorias(d), limpo(mud["categoria"]))
    if "colecoes" in mud:
        novas = []
        for c in mud["colecoes"]:
            c = limpo(c)
            if not c:
                continue
            c = mesmo_nome(d["colecoes"], c)
            if c not in d["colecoes"]:
                d["colecoes"].append(c)
            if c not in novas:
                novas.append(c)
        item["colecoes"] = novas
    if "favorito" in mud:
        item["favorito"] = bool(mud["favorito"])
    if "nota" in mud:
        item["nota"] = str(mud["nota"] or "").strip()[:4000]
    if "fora" in mud:
        item["fora"] = bool(mud["fora"])


def mexe_colecao(d: dict, acao: str, nome: str, novo: str = "") -> None:
    nome, novo = limpo(nome), limpo(novo)
    if acao == "criar":
        if not nome:
            raise ValueError("dê um nome à coleção")
        if mesmo_nome(d["colecoes"], nome) not in d["colecoes"]:
            d["colecoes"].append(nome)
        return
    if nome not in d["colecoes"]:
        raise KeyError("coleção não encontrada")
    if acao == "renomear":
        if not novo:
            raise ValueError("dê um nome à coleção")
        destino = mesmo_nome([c for c in d["colecoes"] if c != nome], novo)   # já existe: junta
        d["colecoes"] = list(dict.fromkeys(destino if c == nome else c for c in d["colecoes"]))
        for i in d["itens"]:
            i["colecoes"] = list(dict.fromkeys(destino if c == nome else c for c in i["colecoes"]))
    elif acao == "apagar":                  # apaga a coleção, nunca os itens
        d["colecoes"].remove(nome)
        for i in d["itens"]:
            i["colecoes"] = [c for c in i["colecoes"] if c != nome]
    else:
        raise ValueError("ação desconhecida")


# ---------- registro ----------

def le_json(p: Path, padrao):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return padrao


def le_descricoes(p: Path) -> list:
    txt = p.read_text(encoding="utf-8").strip()
    dados = (json.loads(txt) if txt.startswith("[")
             else [json.loads(x) for x in txt.splitlines() if x.strip()])
    return sorted(dados, key=lambda e: e.get("n", 0))


def sem_tags(s: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", s)).strip()


def registrar(catalogo: Path, decupa: Path, categoria: str = "", capa: int = 0) -> dict:
    """Põe (ou atualiza) um catálogo na biblioteca. Refazer o catálogo atualiza o item e
    mantém o que a pessoa organizou: título editado, categoria, coleções, favorito e nota."""
    catalogo, decupa = Path(catalogo).resolve(), Path(decupa).resolve()
    pagina = catalogo.read_text(encoding="utf-8")
    descs = le_descricoes(decupa / "descricoes.json")
    if not descs:
        raise ValueError("descricoes.json sem cenas")
    # o nome do catálogo entra na conta: dois vídeos salvos na mesma pasta dividem o _DECUPA
    ident = hashlib.sha1(f"{decupa}|{catalogo.name}".encode("utf-8")).hexdigest()[:12]
    secoes = {s.get("de"): s for s in le_json(decupa / "secoes.json", []) if isinstance(s, dict)}

    # cabeçalho do próprio catálogo: vale também para os montados antes da biblioteca
    m = re.search(r"<title>(.*?)</title>", pagina, re.S)
    titulo = sem_tags(m.group(1)) if m else catalogo.stem
    m = re.search(r'<div class="meta">(.*?)</div>', pagina, re.S)
    url = RX_URL.search(sem_tags(m.group(1)) if m else "")
    fonte = url.group(0).rstrip(".,;)") if url else ""
    if fonte and not fonte.lower().startswith("http"):
        fonte = "https://" + fonte
    m = re.search(r'<div class="pan">.*?<p>(.*?)</p>', pagina, re.S)
    panorama = sem_tags(m.group(1)) if m else ""

    cenas, fim = [], 0.0
    for e in descs:
        desc = e.get("desc")
        desc = desc.get("pt", "") if isinstance(desc, dict) else desc
        nome = str(secoes.get(e.get("n"), {}).get("nome", ""))
        mm = RX_NOME.match(nome)
        fim = max(fim, float(mm.group(2)) if mm else float(e.get("t") or 0))
        cenas.append({"n": e.get("n"), "nome": mm.group(3) if mm else nome, "desc": str(desc or "")})

    midia, copias = base() / "midia", base() / "catalogos"
    midia.mkdir(parents=True, exist_ok=True)
    copias.mkdir(parents=True, exist_ok=True)
    clipes = le_json(decupa / "clipes" / "clipes.json", {})
    escolhida = next((e for e in descs if e.get("n") == capa), descs[0])
    arq_img = decupa / "frames" / str(escolhida.get("img", ""))
    arq_clipe = decupa / "clipes" / str(clipes.get(str(escolhida.get("n")), ""))
    for orig, dest in ((arq_img, midia / f"{ident}.jpg"), (arq_clipe, midia / f"{ident}.mp4")):
        if orig.is_file():
            shutil.copyfile(orig, dest)
    novo = copias / f"{ident}.novo"
    novo.write_text(pagina, encoding="utf-8")
    insiste(lambda: os.replace(novo, copias / f"{ident}.html"))

    with editar() as d:
        item = next((i for i in d["itens"] if i["id"] == ident), None)
        if item is None:
            item = {"id": ident, "criado": time.strftime("%Y-%m-%dT%H:%M:%S",
                                                         time.localtime(catalogo.stat().st_mtime)),
                    "categoria": "", "colecoes": [], "favorito": False, "nota": ""}
            d["itens"].append(item)
        if not item.get("titulo_editado"):
            item["titulo"] = titulo
        item.update(fonte=fonte, panorama=panorama, cenas=cenas, dur=round(fim, 1),
                    pasta=str(decupa.parent), catalogo=str(catalogo), fora=False,
                    capa=(midia / f"{ident}.jpg").is_file(), clipe=(midia / f"{ident}.mp4").is_file())
        if categoria and not item["categoria"]:
            aplica(d, item, {"categoria": categoria})
        return dict(item)


def importar(pasta: Path) -> tuple:
    """Catálogos que já existiam: toda pasta com _DECUPA/descricoes.json e o HTML ao lado."""
    feitos, pulados = [], []
    for raiz, dirs, _ in os.walk(pasta):
        dirs[:] = [x for x in dirs if x not in ("node_modules", ".git", "descartados", "Library")]
        if "_DECUPA" not in dirs:
            continue
        dirs.remove("_DECUPA")
        raiz, decupa = Path(raiz), Path(raiz) / "_DECUPA"
        if not (decupa / "descricoes.json").is_file():
            continue
        paginas = sorted([p for fim in ("*_catalogo.html", "*_resumo.html") for p in raiz.glob(fim)],
                         key=lambda p: p.stat().st_mtime)
        if not paginas:
            pulados.append(f"{raiz}: sem catálogo HTML")
            continue
        try:
            feitos.append(registrar(paginas[-1], decupa)["titulo"])
        except (OSError, ValueError, TypeError) as e:
            pulados.append(f"{raiz}: {e}")
    return feitos, pulados


# ---------- painel ----------

def versao() -> str:
    h = hashlib.sha1()
    for nome in ("biblioteca.py", "painel.html"):
        h.update((AQUI / nome).read_bytes())
    return h.hexdigest()[:12]


VERSAO = versao()


class Pedido(BaseHTTPRequestHandler):
    server_version = "debulhar"
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def host_ok(self) -> bool:
        """Só o próprio computador: barra site de fora que aponte um domínio para 127.0.0.1."""
        return self.headers.get("Host", "") in {f"{h}:{self.server.server_port}"
                                                for h in ("127.0.0.1", "localhost")}

    def manda(self, corpo: bytes, tipo: str, status: int = 200, extra=()):
        self.send_response(status)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cache-Control", "no-cache")
        for k, v in extra:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(corpo)

    def manda_json(self, obj, status: int = 200):
        self.manda(json.dumps(obj, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8", status)

    def manda_arquivo(self, arq: Path, tipo: str, extra=()):
        if not arq.is_file():
            return self.manda_json({"erro": "arquivo não encontrado"}, 404)
        corpo = arq.read_bytes()
        faixa = re.match(r"^bytes=(\d+)-(\d*)$", self.headers.get("Range", ""))   # Safari exige
        if faixa and int(faixa.group(1)) < len(corpo):
            a = int(faixa.group(1))
            b = min(int(faixa.group(2) or len(corpo) - 1), len(corpo) - 1)
            return self.manda(corpo[a:b + 1], tipo, 206,
                              [("Content-Range", f"bytes {a}-{b}/{len(corpo)}"), ("Accept-Ranges", "bytes"), *extra])
        self.manda(corpo, tipo, 200, [("Accept-Ranges", "bytes"), *extra])

    def do_GET(self):
        if not self.host_ok():
            return self.manda_json({"erro": "endereço não permitido"}, 403)
        rota = self.path.split("?")[0]
        try:
            if rota == "/":
                return self.manda_arquivo(AQUI / "painel.html", "text/html; charset=utf-8")
            if rota == "/api/saude":
                return self.manda_json({"app": "debulhar", "versao": VERSAO, "base": str(base())})
            if rota == "/api/itens":
                d = ler()
                return self.manda_json({"itens": [i for i in d["itens"] if not i.get("fora")],
                                        "colecoes": d["colecoes"], "categorias": categorias(d)})
            m = re.match(r"^/(catalogo|capa|clipe)/([0-9a-f]{12})(?:/[^/]*)?$", rota)
            if m:
                pasta, fim, tipo = {"catalogo": ("catalogos", "html", "text/html; charset=utf-8"),
                                    "capa": ("midia", "jpg", "image/jpeg"),
                                    "clipe": ("midia", "mp4", "video/mp4")}[m.group(1)]
                # o catálogo pode ter vindo de outra pessoa: abre isolado, sem alcançar a biblioteca
                isola = ([("Content-Security-Policy", "sandbox allow-scripts allow-downloads allow-modals allow-popups")]
                         if m.group(1) == "catalogo" else [])
                return self.manda_arquivo(base() / pasta / f"{m.group(2)}.{fim}", tipo, isola)
        except (OSError, ValueError) as e:
            return self.manda_json({"erro": f"não consegui ler a biblioteca: {e}"}, 500)
        self.manda_json({"erro": "não encontrado"}, 404)

    def do_POST(self):
        tam = int(self.headers.get("Content-Length") or 0)
        corpo = self.rfile.read(tam) if 0 <= tam <= 1_000_000 else b""
        if not 0 <= tam <= 1_000_000:
            self.close_connection = True
            return self.manda_json({"erro": "pedido grande demais"}, 413)
        # o cabeçalho próprio obriga o navegador a pedir licença antes; site de fora não consegue
        if not self.host_ok() or self.headers.get("X-Debulhar") != "1":
            return self.manda_json({"erro": "pedido não permitido"}, 403)
        try:
            p = json.loads(corpo or b"{}")
            if self.path == "/api/sair":
                self.manda_json({"ok": True})
                threading.Thread(target=self.server.shutdown, daemon=True).start()
                return
            with editar() as d:
                if self.path == "/api/item":
                    aplica(d, acha(d, p["id"]), p)
                elif self.path == "/api/lote":
                    for ident in p["ids"]:
                        i = acha(d, ident)
                        mud = {"categoria": p["categoria"]} if "categoria" in p else {}
                        if p.get("colecao"):
                            mud["colecoes"] = i["colecoes"] + [p["colecao"]]
                        aplica(d, i, mud)
                elif self.path == "/api/colecao":
                    mexe_colecao(d, p["acao"], p["nome"], p.get("novo", ""))
                else:
                    raise KeyError("não encontrado")
            self.manda_json({"ok": True})
        except KeyError as e:
            self.manda_json({"erro": str(e.args[0])}, 404)
        except (ValueError, TypeError, AttributeError) as e:
            self.manda_json({"erro": str(e)}, 400)
        except (OSError, SystemExit) as e:
            self.manda_json({"erro": str(e)}, 500)


class Servidor(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"      # no Windows isso deixaria dois na mesma porta

    def server_bind(self):
        """Sem o getfqdn do HTTPServer: a consulta de nome na rede trava o painel por vários segundos."""
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


DIRETO = urllib.request.build_opener(urllib.request.ProxyHandler({}))      # ignora proxy do sistema


def saude(porta: int):
    try:
        with DIRETO.open(f"http://127.0.0.1:{porta}/api/saude", timeout=1.5) as r:
            d = json.loads(r.read())
            return d if isinstance(d, dict) and d.get("app") == "debulhar" else None
    except (OSError, ValueError):
        return None


def manda_sair(porta: int) -> None:
    with contextlib.suppress(OSError):
        DIRETO.open(urllib.request.Request(
            f"http://127.0.0.1:{porta}/api/sair", data=b"{}", method="POST",
            headers={"X-Debulhar": "1"}), timeout=3).read()
    for _ in range(40):
        if not saude(porta):
            return
        time.sleep(0.05)


def painel(abrir: bool = True, parar: bool = False) -> int:
    """Reaproveita o painel que já está no ar; troca o que ficou de uma versão antiga."""
    b = base()
    b.mkdir(parents=True, exist_ok=True)
    portas, url = range(PORTA, PORTA + 20), None
    for p in portas:
        s = saude(p)
        if not s or s.get("base") != str(b):
            continue
        if parar or s.get("versao") != VERSAO:
            manda_sair(p)
        else:
            url = f"http://127.0.0.1:{p}/"
            break
    if parar:
        print("painel parado")
        return 0
    if not url:
        extra = ({"creationflags": 0x00000008 | 0x00000200} if os.name == "nt"
                 else {"start_new_session": True})
        with open(b / "painel.log", "w", encoding="utf-8") as log:
            subprocess.Popen([sys.executable, str(AQUI / "biblioteca.py"), "servir"], cwd=str(b),
                             stdin=subprocess.DEVNULL, stdout=log, stderr=log, **extra)
        fim = time.time() + 15
        while not url and time.time() < fim:
            time.sleep(0.15)
            try:
                p = int((b / "painel.porta").read_text())
            except (OSError, ValueError):
                continue
            s = saude(p)
            if s and s.get("base") == str(b) and s.get("versao") == VERSAO:
                url = f"http://127.0.0.1:{p}/"
        if not url:
            print(f"o painel não abriu; veja {b / 'painel.log'}", file=sys.stderr)
            return 1
    print(url)
    if abrir:
        webbrowser.open(url)
    return 0


def servir() -> int:
    for p in range(PORTA, PORTA + 20):
        try:
            s = Servidor(("127.0.0.1", p), Pedido)
        except OSError:
            continue
        (base() / "painel.porta").write_text(str(p))
        with s:
            s.serve_forever()
        return 0
    print("nenhuma porta livre", file=sys.stderr)
    return 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="acao", required=True)
    r = sub.add_parser("registrar", help="põe um catálogo na biblioteca")
    r.add_argument("--catalogo", required=True)
    r.add_argument("--decupa", required=True)
    r.add_argument("--categoria", default="")
    r.add_argument("--capa", type=int, default=0, help="número da cena que vira capa (padrão: a 1ª)")
    i = sub.add_parser("importar", help="acha catálogos antigos dentro de uma pasta")
    i.add_argument("pasta")
    sub.add_parser("listar", help="itens, categorias e coleções")
    o = sub.add_parser("organizar", help="muda a categoria ou acrescenta coleções")
    o.add_argument("--id", required=True)
    o.add_argument("--categoria")
    o.add_argument("--colecao", action="append", default=[])
    pn = sub.add_parser("painel", help="abre o painel no navegador")
    pn.add_argument("--sem-abrir", action="store_true")
    pn.add_argument("--parar", action="store_true")
    sub.add_parser("servir")
    a = ap.parse_args()

    if a.acao == "painel":
        return painel(not a.sem_abrir, a.parar)
    if a.acao == "servir":
        return servir()
    try:
        if a.acao == "registrar":
            it = registrar(a.catalogo, a.decupa, a.categoria, a.capa)
            print(json.dumps({k: it[k] for k in ("id", "titulo", "categoria", "colecoes")}, ensure_ascii=False))
        elif a.acao == "importar":
            feitos, pulados = importar(Path(a.pasta).expanduser())
            print(json.dumps({"importados": feitos, "pulados": pulados}, ensure_ascii=False, indent=1))
        elif a.acao == "listar":
            d = ler()
            print(json.dumps({"categorias": categorias(d), "colecoes": d["colecoes"],
                              "itens": [{k: i.get(k) for k in ("id", "titulo", "categoria", "colecoes", "fonte", "criado")}
                                        for i in d["itens"] if not i.get("fora")]}, ensure_ascii=False, indent=1))
        else:
            with editar() as d:
                it = acha(d, a.id)
                mud = {"colecoes": it["colecoes"] + a.colecao}
                if a.categoria is not None:
                    mud["categoria"] = a.categoria
                aplica(d, it, mud)
            print("ok")
    except (OSError, ValueError, KeyError) as e:
        print(f"ERRO: {e.args[0] if isinstance(e, KeyError) else e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
