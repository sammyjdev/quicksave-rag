"""Latency round: local first stage without embedding. Fake sender, no network."""
import json
import escolha_lat, rodada_lat
from tests.test_lat_s1 import BaseLat, RR4

RR06 = "Qwen/Qwen3-Reranker-0.6B"


def entrada(hits, p95, ram=2**30, usd=0.01, pos1=None, cache="não"):
    qs = []
    for i in range(83):
        lg = "pt" if i < 50 else "en"
        qs.append({"id": f"q{i}", "lingua": lg, "hit": int(i < hits), "mrr": 0.5, "t": p95, "t_emb": 0.0, "t_1o": 0.0, "t_rr": p95, "chamadas": 1,
                   "tokens": 10, "usd": usd / 83, "reuso": "não", "hedge": "não", "cache": cache,
                   "pos1": (pos1(i) if pos1 else 1)})
    return {"perguntas": qs, "ram": ram, "usd_est": usd, "usd_real": usd}


class TestS3(BaseLat):
    def gravar(self, **d):
        self.evl.mkdir(parents=True, exist_ok=True)
        (self.evl / "dev-lat.json").write_text(json.dumps(d), encoding="utf-8")

    def test_T136_AC15_k_local_e_o_menor_k_que_passa_a_regra_de_recall(self):
        """T-136: K_local is the smallest K in {10,20,30,40} with recall >= 79/83 and pt >= 46/50; None if none does"""
        pos = lambda i: 25 if i < 80 else 99
        self.assertEqual(escolha_lat.k_local(entrada(0, 0.1, pos1=pos)), 30)
        self.assertIsNone(escolha_lat.k_local(entrada(0, 0.1, pos1=lambda i: 99 if i < 10 else 3)))
        self.assertEqual(escolha_lat.k_local(entrada(0, 0.1)), 10)

    def test_T137_AC15_descartado_escreve_a_frase_e_nao_chama_a_api(self):
        """T-137: WHEN no K qualifies THEN s3-lat.md says `1.º estágio local descartado: recall@40 x/83, pt y/50`, `embedding local descartado: cosseno ...`, 0 calls, 0 ledger lines"""
        self.gravar(**{"1o:local": entrada(0, 0.1, pos1=lambda i: 99)})
        rc, out, err = self.run_lab("lat-s3")
        self.assertEqual(rc, 0, err)
        t = (self.evl / "s3-lat.md").read_text(encoding="utf-8")
        self.assertIn("1.º estágio local descartado: recall@40 0/83, pt 0/50", t)
        self.assertIn("embedding local descartado: cosseno", t)
        self.assertEqual(self.api_lat.chamadas, [])
        self.assertEqual(self.livro_lat(), [])
        self.assertTrue(t.rstrip().endswith("veredito: humano"))

    def test_T138_AC15_mede_as_2_melhores_configs_do_s2_sobre_o_local_sem_embedding(self):
        """T-138: with K_local = 20, the 2 S2 configs with the lowest p95 (hit >= 79/83) run over the local first stage at K 20, 0 embedding calls"""
        s2 = {rodada_lat.S2_BRACOS[0]: entrada(80, 0.5), rodada_lat.S2_BRACOS[1]: entrada(80, 0.3), rodada_lat.S2_BRACOS[2]: entrada(60, 0.1),
              rodada_lat.S2_BRACOS[3]: entrada(80, 0.4)}
        self.gravar(**s2, **{"1o:local": entrada(0, 0.1, pos1=lambda i: 15)})
        rc, out, err = self.run_lab("lat-s3")
        self.assertEqual(rc, 0, err)
        d = json.loads((self.evl / "dev-lat.json").read_text(encoding="utf-8"))
        novos = [n for n in d if n.endswith(":local") and n.startswith("rr:")]
        self.assertEqual(len(novos), 2)
        self.assertEqual({rodada_lat.ler_braco(n)["K"] for n in novos}, {20})
        self.assertEqual({(rodada_lat.ler_braco(n)["modelo"], rodada_lat.ler_braco(n)["texto"]) for n in novos}, {(RR4, "trecho")} | {(RR06, "trecho")})
        self.assertEqual(self.api_lat.embeddings(), [])
        self.assertTrue((self.evl / "s3-lat.md").exists())
