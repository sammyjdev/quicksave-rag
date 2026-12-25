"""Round 2: arms `rr:<reranker>:<K>` over the best first stage and the choice by score. Fake sender, no network."""
import json
import perguntas
from tests.test_r2_s3 import BaseS3, FakeApi, KEY
import rerank_r2, escolha_r2

RR4 = "Qwen/Qwen3-Reranker-4B"
INSTR = "Given a question about tabletop RPG rules, in English or Portuguese, retrieve the rulebook page that answers it"


class RrApi(FakeApi):
    inverte = False
    def __call__(self, url, cab, corpo, timeout):
        if "/inference/" in url:
            c = json.loads(corpo)
            self.chamadas.append((url, cab, c))
            n = len(c["documents"])
            return 200, {"scores": ([float(i) for i in range(n)] if self.inverte else [1.0] * n), "input_tokens": 10 * n}
        return super().__call__(url, cab, corpo, timeout)
    def rerankings(self):
        return [x for x in self.chamadas if "/inference/" in x[0]]


def braco(hit_en, hit_pt, p95=0.1, ram=2**30, usd=0.0, n_en=50, n_pt=33):
    pq = [{"id": f"e{i}", "lingua": "en", "hit": int(i < round(hit_en * n_en)), "mrr": 0, "t": p95} for i in range(n_en)]
    pq += [{"id": f"p{i}", "lingua": "pt", "hit": int(i < round(hit_pt * n_pt)), "mrr": 0, "t": p95} for i in range(n_pt)]
    return {"perguntas": pq, "ram": ram, "usd_real": usd}


class TestPontuacao(BaseS3):
    def test_T111_AC19_ordena_por_nota_empate_fica_na_ordem_do_primeiro_estagio(self):
        """T-111: pages [3,7,9], scores [0.1,0.9,0.5] -> [7,9,3]; ties keep first-stage order"""
        self.assertEqual(rerank_r2.ordenar([3, 7, 9], [0.1, 0.9, 0.5]), [7, 9, 3])
        self.assertEqual(rerank_r2.ordenar([5, 1, 8], [0.5, 0.5, 0.5]), [5, 1, 8])
        self.assertEqual(rerank_r2.ordenar([5, 1, 8, 2], [0.5, 0.9, 0.5, 0.9]), [1, 2, 5, 8])

    def test_T112_AC21_pontuacao_067_en_033_pt_limites_e_desempate(self):
        """T-112: A en 0.80/pt 0.50 -> 0.701; B en 0.76/pt 0.60 -> 0.7072 -> B; p95 above the goal no longer eliminates (rule changed during the build); RAM above the limit, or not 83 questions, are out; ties: lower p95, then lower US$ per question"""
        a, b = braco(0.80, 16 / 33), braco(0.76, 20 / 33)
        self.assertAlmostEqual(escolha_r2.pontuar(0.80, 0.50), 0.701, places=4)
        self.assertAlmostEqual(escolha_r2.pontuar(0.76, 0.60), 0.7072, places=4)
        self.assertAlmostEqual(escolha_r2.pontuacao(braco(0.80, 20 / 33)), 0.67 * 0.80 + 0.33 * 20 / 33, places=6)
        todos = {"A": a, "B": b}
        self.assertEqual(escolha_r2.melhor(todos), "B")
        todos["C"] = braco(1.0, 1.0, p95=0.6)
        self.assertEqual(escolha_r2.melhor(todos), "C")  # p95 outside the goal does not eliminate (rule changed during the build)
        del todos["C"]
        todos["D"] = braco(1.0, 1.0, ram=int(1.6 * 2**30))
        curta = braco(1.0, 1.0); curta["perguntas"] = curta["perguntas"][:-1]
        todos["E"] = curta
        self.assertEqual(escolha_r2.melhor(todos), "B")
        todos["F"] = braco(0.76, 0.60, p95=0.05)
        self.assertEqual(escolha_r2.melhor(todos), "F")
        todos["G"] = braco(0.76, 0.60, p95=0.05, usd=0.001)
        self.assertEqual(escolha_r2.elegiveis(todos)[:2], ["F", "G"])
        self.assertEqual(escolha_r2.melhor(todos, sem_prefixo="F"), "G")


class TestBracoRr(BaseS3):
    def setUp(self):
        super().setUp()
        self.api = RrApi()
        self.api_r2.SENDER = self.api

    def test_T113_AC19_20_uma_chamada_por_pergunta_pagina_inteira_instrucao_fixa_e_relatorio(self):
        """T-113: 1 rerank call per question (+2 warm-up), top K pages in full text, fixed English instruction, queries repeated per document; `s5-r2-rerank.md` names the first stage, shows it without rerank, p95 counts both; US$ from the ledger"""
        rc, out, err = self.run_lab("avaliar-r2", "--braco", f"rr:{RR4}:10")
        self.assertEqual(rc, 0, err)
        self.assertIn("1.º estágio: base", out)
        rr = self.api.rerankings()
        self.assertEqual(len(rr), 85)
        url, cab, c = rr[0]
        self.assertTrue(url.endswith(f"/inference/{RR4}"))
        self.assertEqual(c["instruction"], INSTR)
        self.assertLessEqual(len(c["documents"]), 10)
        self.assertEqual(len(c["queries"]), len(c["documents"]))
        brutas = perguntas._paginas_brutas(self.corpus)
        self.assertTrue(all(d in brutas.values() for d in c["documents"]))
        t = (self.ev2 / "s5-r2-rerank.md").read_text(encoding="utf-8")
        for trecho in (f"rr:{RR4}:10", "| base |", "1.º estágio", "conta o 1.º estágio e a chamada de rerank", "n=83", "US$ real", "ganho sobre `base`"):
            self.assertIn(trecho, t)
        self.assertTrue(t.rstrip().endswith("veredito: humano"))
        d = json.loads((self.ev2 / "dev-r2.json").read_text(encoding="utf-8"))
        self.assertEqual(d[f"rr:{RR4}:10"]["primeiro"], "base")
        self.assertGreater(d[f"rr:{RR4}:10"]["usd_real"], 0)
        self.assertTrue(all(l["slice"] == "S5" for l in self.livro()))

    def test_T114_AC19_nota_reordena_as_k_paginas_e_mantem_o_resto(self):
        """T-114: with reversed scores the reranked top-K is the first-stage top-K reversed, the rest stays; K = 20 allowed"""
        self.api.inverte = True
        self.assertEqual(self.run_lab("avaliar-r2", "--braco", f"rr:{RR4}:20")[0], 0)
        self.assertEqual(len(self.api.rerankings()), 85)
        self.assertLessEqual(max(len(c[2]["documents"]) for c in self.api.rerankings()), 20)

    def test_T115_AC19_entradas_ruins_bloqueio_e_trava_saem_sem_chamada(self):
        """T-115: K 15, unknown model, --split final, no key -> 2; smoke report no longer blocks (still 4 by the ledger); ledger at the dev limit -> 4; 0 rerank calls"""
        for a in (f"rr:{RR4}:15", "rr:Qwen/Qwen3-Embedding-4B:10", "rr:Modelo/X:10"):
            self.assertEqual(self.run_lab("avaliar-r2", "--braco", a)[0], 2, a)
        self.assertEqual(self.run_lab("avaliar-r2", "--braco", f"rr:{RR4}:10", "--split", "final")[0], 2)
        with open(self.ev2 / "gasto.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": "x", "id": "c9999", "estado": "fechada", "comando": "outro", "slice": "S3", "modelo": "m", "tokens_est": 1,
                                "usd_est": 0.6, "tokens_api": 1, "usd_real": 0.6}) + "\n")
        rc, out, err = self.run_lab("avaliar-r2", "--braco", f"rr:{RR4}:10")
        self.assertEqual(rc, 4)
        self.assertIn("estimativa", out)
        (self.ev2 / "s3-r2-fumaca.md").write_text("round trip acima de 0,5 s\n", encoding="utf-8")
        self.assertEqual(self.run_lab("avaliar-r2", "--braco", f"rr:{RR4}:10")[0], 4)  # the smoke-test report no longer blocks
        import os
        os.environ.pop("LAB_API_KEY")
        self.assertEqual(self.run_lab("avaliar-r2", "--braco", f"rr:{RR4}:10")[0], 2)
        self.assertEqual(self.api.rerankings(), [])


if __name__ == "__main__":
    import unittest
    unittest.main()
