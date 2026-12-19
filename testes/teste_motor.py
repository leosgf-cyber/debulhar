"""Testes das partes puras: cortes, planos, estabilidade, renumeração da mescla e marcação
de menções no catálogo.
  python3 testes/teste_motor.py [pasta da skill]   (padrão: ../skill)
"""
import http.client
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

SKILL = sys.argv.pop(1) if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "..", "skill")
sys.path.insert(0, os.path.abspath(SKILL))

import motor  # noqa: E402
import mesclar_cenas as mc  # noqa: E402
import montar_catalogo as cat  # noqa: E402
import biblioteca as bib  # noqa: E402


class Motor(unittest.TestCase):
    def test_corte_fixo_e_relativo(self):
        notas = [(0.04 * i, 0.01) for i in range(50)]
        notas[10] = (0.4, 0.5)     # régua fixa
        notas[30] = (1.2, 0.08)    # pico relativo
        notas[31] = (1.24, 0.06)   # vizinho do pico: vira 1 corte só
        self.assertEqual(motor.cortes_por_nota(notas), [0.4, 1.2])

    def test_planos_cobrem_o_video(self):
        self.assertEqual(motor.montar_planos([1.0, 2.5, 9.0], 3.0), [(0.0, 1.0), (1.0, 2.5), (2.5, 3.0)])
        self.assertEqual(motor.montar_planos([], 0), [])

    def test_estabilidade(self):
        self.assertEqual(motor.estabilidade([0.1, 0.2, 0.1]), "estavel")      # estático
        self.assertEqual(motor.estabilidade([10, 10.5, 9.8, 10.1]), "estavel")
        self.assertEqual(motor.estabilidade([2, 30, 1, 25]), "tremida")
        self.assertIsNone(motor.estabilidade([5]))

    def test_timestamps(self):
        self.assertEqual(motor.timestamps_analise(0, 0.5), [0.25])
        self.assertEqual(motor.timestamps_analise(0, 2), [0.2, 1.0, 1.8])

    def test_slug(self):
        self.assertEqual(motor.slug("Vídeo de Ação [Ab12]"), "video-de-acao-ab12")


class Mescla(unittest.TestCase):
    def test_mapa(self):
        novo = mc.mapa_novo([(2, 3), (5, 7)], 8)
        self.assertEqual([novo[n] for n in range(1, 9)], [1, 2, 2, 3, 4, 4, 4, 5])

    def test_remapeia_e_avisa(self):
        novo = mc.mapa_novo([(2, 3)], 5)
        av = []
        self.assertEqual(mc.remapeia("a cena 4 e as cenas 1 a 5", novo, av), "a cena 3 e as cenas 1 a 4")
        self.assertEqual(av, [])
        mc.remapeia("as cenas 2 e 3", novo, av)
        self.assertEqual(len(av), 1)

    def test_junta_planos(self):
        j = mc.junta([{"in": 0, "out": 1, "dur": 1, "movimento": 10, "nitidez": 1, "brilho": 1, "estabilidade": "estavel"},
                      {"in": 1, "out": 4, "dur": 3, "movimento": 2, "nitidez": 1, "brilho": 1, "estabilidade": "media"}])
        self.assertEqual((j["out"], j["dur"], j["movimento"], j["estabilidade"]), (4, 4, 4.0, "media"))

    def test_faixa_invalida(self):
        with self.assertRaises(SystemExit):
            mc.le_faixas("3-3", 10)
        with self.assertRaises(SystemExit):
            mc.le_faixas("2-4,4-5", 10)


class Catalogo(unittest.TestCase):
    def test_contraste_do_selo(self):
        # fundo escuro com texto escuro (tema do 17/12) vira branco; amarelo pede preto
        self.assertEqual(cat.texto_sobre("#1a1a1a", "#141414"), "#ffffff")
        self.assertEqual(cat.texto_sobre("#1a1a1a", ""), "#ffffff")
        self.assertEqual(cat.texto_sobre("#ffd400", "#ffffff"), "#111111")
        self.assertEqual(cat.texto_sobre("#ffffff", "#1d2433"), "#1d2433")
        self.assertEqual(cat.texto_sobre("#000", "#ffd400"), "#ffd400")

    def test_acha_clipes(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "frames").mkdir()
            ent = [{"n": 1}, {"n": 2}]
            self.assertEqual(cat.acha_clipes(d / "frames", None, ent), (None, {}, [1, 2]))
            (d / "clipes").mkdir()
            (d / "clipes/clipes.json").write_text('{"1": "a.mp4", "2": "b.mp4"}')
            (d / "clipes/a.mp4").write_bytes(b"x")
            self.assertEqual(cat.acha_clipes(d / "frames", None, ent)[2], [2])   # b.mp4 não existe
            (d / "clipes/b.mp4").write_bytes(b"x")
            self.assertEqual(cat.acha_clipes(d / "frames", None, ent)[2], [])

    def test_marca_refs(self):
        h = cat.marca_refs("a cena 20 e as cenas 8 a 14")
        self.assertEqual(h.count('class="ref"'), 3)

    def test_marca_contagens(self):
        h = cat.marca_contagens("29 cenas · 29 seções · 3 planos", 29, 29)
        self.assertIn('<span class="n-takes">29</span> cenas', h)
        self.assertIn('<span class="n-secoes">29</span> seções', h)
        self.assertIn("3 planos", h)


class Biblioteca(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp())
        self.antes = os.environ.get("DEBULHAR_BIBLIOTECA")
        os.environ["DEBULHAR_BIBLIOTECA"] = str(self.t / "bib")     # nunca a da pessoa

    def tearDown(self):
        if self.antes is None:
            del os.environ["DEBULHAR_BIBLIOTECA"]
        else:
            os.environ["DEBULHAR_BIBLIOTECA"] = self.antes
        shutil.rmtree(self.t, ignore_errors=True)

    def reel(self, nome="reel", titulo="Filme & Cia"):
        d = self.t / nome / "_DECUPA"
        (d / "frames").mkdir(parents=True, exist_ok=True)
        (d / "clipes").mkdir(exist_ok=True)
        (d / "frames" / "a.jpg").write_bytes(b"jpg")
        (d / "clipes" / "a.mp4").write_bytes(b"0123456789")
        (d / "clipes" / "clipes.json").write_text('{"1": "a.mp4"}', encoding="utf-8")
        (d / "descricoes.json").write_text(json.dumps([{"n": 1, "t": 1, "img": "a.jpg", "desc": "Ação"}]),
                                           encoding="utf-8")
        (d / "secoes.json").write_text(json.dumps([{"de": 1, "ate": 1, "nome": "CENA 1 · 0.00–2.50s · Abre"}]),
                                       encoding="utf-8")
        pag = d.parent / "X_catalogo.html"
        pag.write_text(f"<title>{titulo.replace('&', '&amp;')}</title>"
                       '<div class="meta">Fonte: instagram.com/reel/abc/ · 2 s</div>', encoding="utf-8")
        return pag, d

    def test_registra_e_refaz_sem_perder_a_organizacao(self):
        pag, d = self.reel()
        it = bib.registrar(pag, d, "Hotel")
        self.assertEqual((it["titulo"], it["fonte"], it["dur"], it["cenas"][0]["nome"]),
                         ("Filme & Cia", "https://instagram.com/reel/abc/", 2.5, "Abre"))
        self.assertTrue(it["capa"] and it["clipe"])
        with bib.editar() as b:
            bib.aplica(b, b["itens"][0], {"titulo": "Meu nome", "colecoes": ["Luz", "luz"], "favorito": True,
                                          "nota": "ver de novo", "id": "x"})
        self.reel(titulo="Outro título")
        it = bib.registrar(pag, d, "Moda")
        self.assertEqual((it["titulo"], it["categoria"], it["colecoes"], it["favorito"], it["nota"]),
                         ("Meu nome", "Hotel", ["Luz"], True, "ver de novo"))
        self.assertEqual(len(bib.ler()["itens"]), 1)

    def test_dois_videos_na_mesma_pasta(self):
        pag, d = self.reel()
        a = bib.registrar(pag, d, "Hotel")
        outra = pag.with_name("Y_catalogo.html")
        outra.write_text("<title>Outro filme</title>", encoding="utf-8")
        b = bib.registrar(outra, d)
        self.assertNotEqual(a["id"], b["id"])
        self.assertEqual([(i["titulo"], i["categoria"]) for i in bib.ler()["itens"]],
                         [("Filme & Cia", "Hotel"), ("Outro filme", "")])

    def test_formato_estranho_ou_mais_novo_nao_e_tocado(self):
        pag, d = self.reel()
        bib.base().mkdir(parents=True)
        arq = bib.base() / "biblioteca.json"
        for txt in ("[]", '{"versao": 2, "itens": [], "colecoes": []}'):
            arq.write_text(txt, encoding="utf-8")
            with self.assertRaises(ValueError):
                bib.registrar(pag, d)
            self.assertEqual(arq.read_text(encoding="utf-8"), txt)

    def test_colecoes(self):
        pag, d = self.reel()
        bib.registrar(pag, d)
        with bib.editar() as b:
            bib.aplica(b, b["itens"][0], {"colecoes": ["A", "B"]})
            bib.mexe_colecao(b, "renomear", "A", "b")           # nome que já existe: junta
            self.assertEqual((b["colecoes"], b["itens"][0]["colecoes"]), (["B"], ["B"]))
            bib.mexe_colecao(b, "apagar", "B")
            self.assertEqual((b["colecoes"], b["itens"][0]["colecoes"]), ([], []))
        self.assertEqual(len(bib.ler()["itens"]), 1)

    def test_arquivo_estragado_nao_e_sobrescrito(self):
        pag, d = self.reel()
        bib.registrar(pag, d)
        arq = bib.base() / "biblioteca.json"
        arq.write_text("{quebrado", encoding="utf-8")
        with self.assertRaises(ValueError):
            bib.registrar(pag, d)
        self.assertEqual(arq.read_text(encoding="utf-8"), "{quebrado")
        self.assertFalse((bib.base() / ".trava").exists())

    def test_escrita_simultanea(self):
        reels = [self.reel(f"r{i}") for i in range(12)]
        fios = [threading.Thread(target=bib.registrar, args=r) for r in reels]
        [f.start() for f in fios]
        [f.join() for f in fios]
        self.assertEqual(len(bib.ler()["itens"]), 12)

    def test_importar(self):
        self.reel("a")
        self.reel("sub/b")
        (self.t / "c" / "_DECUPA").mkdir(parents=True)
        (self.t / "c" / "_DECUPA" / "descricoes.json").write_text("[]", encoding="utf-8")
        feitos, pulados = bib.importar(self.t)
        self.assertEqual((len(feitos), len(pulados)), (2, 1))

    def test_servidor(self):
        pag, d = self.reel()
        ident = bib.registrar(pag, d)["id"]
        with mock.patch("socket.getfqdn", side_effect=AssertionError("consulta de nome na rede")):
            s = bib.Servidor(("127.0.0.1", 0), bib.Pedido)
        fio = threading.Thread(target=s.serve_forever)
        fio.start()

        def pede(metodo, rota, corpo=None, **cab):
            c = http.client.HTTPConnection("127.0.0.1", s.server_port, timeout=5)
            c.request(metodo, rota, corpo, {k.replace("_", "-"): v for k, v in cab.items()})
            r = c.getresponse()
            saida = r.status, r.read()
            self.csp = r.getheader("Content-Security-Policy") or ""
            c.close()
            return saida
        try:
            self.assertEqual(pede("GET", "/")[0], 200)
            self.assertEqual(pede("GET", "/api/itens", Host="site-de-fora.com")[0], 403)
            self.assertEqual(pede("GET", f"/clipe/{ident}", Range="bytes=2-4"), (206, b"234"))
            self.assertEqual(pede("GET", "/catalogo/../../x")[0], 404)
            self.assertEqual(pede("GET", f"/catalogo/{ident}/X_catalogo.html")[0], 200)
            self.assertTrue(self.csp.startswith("sandbox"))             # sem isso, alcança a API
            self.assertNotIn("same-origin", self.csp)
            mud = json.dumps({"id": ident, "categoria": "Hotel"})
            self.assertEqual(pede("POST", "/api/item", mud)[0], 403)
            self.assertEqual(bib.ler()["itens"][0]["categoria"], "")
            self.assertEqual(pede("POST", "/api/item", mud, X_Debulhar="1")[0], 200)
            self.assertEqual(bib.ler()["itens"][0]["categoria"], "Hotel")
            self.assertEqual(pede("POST", "/api/item", '{"id": "000000000000"}', X_Debulhar="1")[0], 404)
            self.assertEqual(pede("POST", "/api/sair", "{}", X_Debulhar="1")[0], 200)
            fio.join(5)
            self.assertFalse(fio.is_alive())
        finally:
            if fio.is_alive():
                s.shutdown()
            s.server_close()


if __name__ == "__main__":
    unittest.main(verbosity=1)
