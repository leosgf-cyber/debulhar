"""Testes das partes puras: cortes, planos, estabilidade, renumeração da mescla e marcação
de menções no catálogo.
  python3 testes/teste_motor.py [pasta da skill]   (padrão: ../skill)
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = sys.argv.pop(1) if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "..", "skill")
sys.path.insert(0, os.path.abspath(SKILL))

import motor  # noqa: E402
import mesclar_cenas as mc  # noqa: E402
import montar_catalogo as cat  # noqa: E402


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


if __name__ == "__main__":
    unittest.main(verbosity=1)
