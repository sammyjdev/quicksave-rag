"""Latency round: short text and a smaller K in the rerank. Fake sender, no network."""
import perguntas, texto_lat
from tests.test_lat_s1 import BaseLat

RR06 = "Qwen/Qwen3-Reranker-0.6B"


class TestTextoLat(BaseLat):
    def caso_T131_AC12_modos_pagina_corte_e_trecho_de_maior_bm25(self):
        """T-131: `pagina` = whole page, `corte:1200` = first 1200 chars, `trecho:1200` = the window (step 600) with the highest local BM25 for the question; a short page is sent whole; ties pick the first window"""
        longa = ("alfa " * 300) + "dragão azul sopra gelo " + ("beta " * 600) + ("gama " * 300)
        j = texto_lat.Janelas({("d", 1): longa, ("d", 2): "curta"})
        self.assertEqual(j.texto("pagina", ("d", 1), "dragão azul"), longa)
        self.assertEqual(j.texto("corte", ("d", 1), "dragão azul"), longa[:1200])
        t = j.texto("trecho", ("d", 1), "dragão azul")
        self.assertEqual(len(t), 1200)
        self.assertIn("dragão azul", t)
        self.assertIn(t, longa)
        self.assertEqual(j.texto("trecho", ("d", 2), "x"), "curta")
        self.assertEqual(j.texto("trecho", ("d", 1), "zzz"), longa[:1200])
        self.assertEqual(len(texto_lat.janelas("x" * 1800)[1]), 1200)
        self.assertEqual(texto_lat.janelas("x" * 1800)[1], "x" * 1200)


class TestBracos(BaseLat):


    def caso_T134_AC14_texto_enviado_e_trecho_de_pagina_cc_by(self):
        """T-134: every document text sent by `lat-s2` is a substring of a CC-BY-4.0 page"""
        self.assertEqual(self.run_lab("lat-s2")[0], 0)
        brutas = perguntas._paginas_brutas(self.corpus)
        paginas = list(brutas.values())
        for c in self.rerankings()[:200]:
            for x in c[2]["documents"]:
                self.assertTrue(any(x in p for p in paginas))

    def caso_T135_AC14_previsao_de_braco_acima_de_0_20_para_antes_da_chamada(self):
        """T-135: a forecast above US$ 0.20 for one arm stops with exit 4 and 0 calls"""
        import metas_lat
        from unittest import mock
        with mock.patch.object(metas_lat, "PREVISAO_BRACO_USD", 0.0001):
            rc, out, err = self.run_lab("lat-s2")
        self.assertEqual(rc, 4)
        self.assertIn("pare e avise o dono da rodada", err)
        self.assertEqual(self.api_lat.chamadas, [])
