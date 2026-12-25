"""Latency round: short text and a smaller K in the rerank. Fake sender, no network."""
import json
import perguntas, texto_lat, rodada_lat
from tests.test_lat_s1 import BaseLat, RR4

RR06 = "Qwen/Qwen3-Reranker-0.6B"


class TestTextoLat(BaseLat):
    def test_T131_AC12_modos_pagina_corte_e_trecho_de_maior_bm25(self):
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
    def test_T132_AC13_k_e_modelo_fora_do_conjunto_saem_2_sem_chamada(self):
        """T-132: K outside {5,10,20,30,40}, another model or an unknown text mode -> exit 2, 0 calls; K 30 and 40 and both rerankers are accepted"""
        for a in (f"rr:{RR4}:15:pagina", "rr:Qwen/Qwen3-Reranker-8B:10:pagina", "rr:Modelo/X:10:pagina", f"rr:{RR4}:10:meio", f"rr:{RR4}:10:trecho:lotes3"):
            self.assertEqual(self.run_lab("avaliar-lat", "--braco", a)[0], 2, a)
        self.assertEqual(self.api_lat.chamadas, [])
        for k in (5, 10, 20, 30, 40):
            for m in (RR4, RR06):
                self.assertEqual(rodada_lat.ler_braco(f"rr:{m}:{k}:corte")["K"], k)

    def test_T133_AC14_s2_mede_6_bracos_e_escreve_o_relatorio(self):
        """T-133: `lat-s2` measures the 6 arms (`4B:10:trecho`, `4B:5:trecho`, `0.6B:10:trecho`, `0.6B:5:trecho`, `4B:10:corte`, `4B:20:trecho`) on dev with the 8B first stage; `s2-lat.md` has hit@5, pt, MRR, p50/p95 per stage, tokens and US$ estimated and real"""
        rc, out, err = self.run_lab("lat-s2")
        self.assertEqual(rc, 0, err)
        d = json.loads((self.evl / "dev-lat.json").read_text(encoding="utf-8"))
        for n in rodada_lat.S2_BRACOS:
            self.assertEqual(len(d[n]["perguntas"]), 83, n)
            self.assertGreater(d[n]["usd_real"], 0)
        self.assertEqual(len(self.rerankings()), 6 * 85)
        sub = [c for c in self.rerankings() if c[0].endswith(RR06)]
        self.assertTrue(all(len(c[2]["documents"]) <= 10 for c in sub))
        # `trecho`/`corte`: no document exceeds 1200 characters
        self.assertTrue(all(len(x) <= 1200 for c in self.rerankings() for x in c[2]["documents"]))
        t = (self.evl / "s2-lat.md").read_text(encoding="utf-8")
        for trecho in ("hit@5", "`pt`", "MRR@10", "p50 / p95", "`t_rr`", "tokens por pergunta", "US$ estimado", "US$ real", RR06, "trecho", "corte", "n=83"):
            self.assertIn(trecho, t)
        self.assertTrue(t.rstrip().endswith("veredito: humano"))
        self.assertTrue(all(l["slice"] == "S2" for l in self.livro_lat() if l["estado"] != "estimativa"))

    def test_T134_AC14_texto_enviado_e_trecho_de_pagina_cc_by(self):
        """T-134: every document text sent by `lat-s2` is a substring of a CC-BY-4.0 page"""
        self.assertEqual(self.run_lab("lat-s2")[0], 0)
        brutas = perguntas._paginas_brutas(self.corpus)
        paginas = list(brutas.values())
        for c in self.rerankings()[:200]:
            for x in c[2]["documents"]:
                self.assertTrue(any(x in p for p in paginas))

    def test_T135_AC14_previsao_de_braco_acima_de_0_20_para_antes_da_chamada(self):
        """T-135: a forecast above US$ 0.20 for one arm stops with exit 4 and 0 calls"""
        import metas_lat
        from unittest import mock
        with mock.patch.object(metas_lat, "PREVISAO_BRACO_USD", 0.0001):
            rc, out, err = self.run_lab("lat-s2")
        self.assertEqual(rc, 4)
        self.assertIn("pare e avise o dono da rodada", err)
        self.assertEqual(self.api_lat.chamadas, [])
