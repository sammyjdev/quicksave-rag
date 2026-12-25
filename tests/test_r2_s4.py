"""Round 2: LLM chunker. Fake sender, no network."""
import json, os
import busca, gasto, perguntas
from tests.test_r2_s3 import BaseS3, FakeApi, KEY, Q3
import chunker

LLM = "exemplo/llm-de-teste"


class ChatApi(FakeApi):
    resposta = "[2]"
    def __call__(self, url, cab, corpo, timeout):
        if url.endswith("/chat/completions"):
            c = json.loads(corpo)
            self.chamadas.append((url, cab, c))
            return 200, {"choices": [{"message": {"content": self.resposta}}], "usage": {"prompt_tokens": 100, "completion_tokens": 5}}
        return super().__call__(url, cab, corpo, timeout)
    def chats(self):
        return [x for x in self.chamadas if x[0].endswith("/chat/completions")]


class TestCortar(BaseS3):
    L10 = [f"linha {i}" for i in range(1, 11)]

    def test_T104_AC17_resposta_valida_corta_nas_linhas_e_linha_1_sempre_abre(self):
        """T-104: 10 lines, reply [4, 8] -> chunks 1-3, 4-7, 8-10, fallback False; [1, 5] does not duplicate line 1; [] = one chunk"""
        cs, fb = chunker.cortar(self.L10, "[4, 8]")
        self.assertFalse(fb)
        self.assertEqual(cs, ["linha 1 linha 2 linha 3", "linha 4 linha 5 linha 6 linha 7", "linha 8 linha 9 linha 10"])
        cs, fb = chunker.cortar(self.L10, " [1, 5]\n")
        self.assertEqual((len(cs), fb), (2, False))
        cs, fb = chunker.cortar(self.L10, "[]")
        self.assertEqual((len(cs), fb), (1, False))

    def test_T105_AC17_resposta_invalida_vira_pagina_inteira_e_conta_fallback(self):
        """T-105: `ok`, non-increasing, out of range, bool, float, non-list -> one chunk and fallback True"""
        for r in ("ok", "[4, 4]", "[8, 4]", "[0, 3]", "[11]", "[true]", "[2.5]", '{"a": 1}', "", "[4, 8] depois"):
            cs, fb = chunker.cortar(self.L10, r)
            self.assertTrue(fb, r)
            self.assertEqual(cs, [" ".join(self.L10)], r)

    def test_T106_AC17_trecho_acima_de_400_palavras_parte_em_400(self):
        """T-106: a chunk of 450 words is split at 400 (400 + 50); fallback pages too"""
        linhas = [" ".join(f"w{i}" for i in range(450)), "fim"]
        cs, fb = chunker.cortar(linhas, "[2]")
        self.assertEqual([len(c.split()) for c in cs], [400, 50, 1])
        cs, fb = chunker.cortar(linhas, "ok")
        self.assertEqual([len(c.split()) for c in cs], [400, 51])


class TestChunkLlm(BaseS3):
    def setUp(self):
        super().setUp()
        self.api = ChatApi()
        self.api_r2.SENDER = self.api
        self.paginas = [(d, p, t) for (d, p), t in sorted(perguntas._paginas_brutas(self.corpus).items()) if t.strip()]

    def test_T107_AC17_uma_chamada_por_pagina_prompt_fixo_cache_e_segunda_corrida_0_chamadas(self):
        """T-107: 1 chat per non-empty page (model, temperature 0, max_tokens 200, fixed prompt + numbered lines); cache by sha; 2nd run 0 calls and 0 ledger lines; writes indices/chunks-llm.jsonl"""
        self.api.resposta = "ok"
        rc, out, err = self.run_lab("chunk-llm")
        self.assertEqual(rc, 0, err)
        self.assertIn("estimativa", out)
        self.assertIn(f"fallback: {len(self.paginas)}", out)
        ch = self.api.chats()
        self.assertEqual(len(ch), len(self.paginas))
        c = ch[0][2]
        self.assertEqual((c["model"], c["temperature"], c["max_tokens"]), (LLM, 0, 200))
        self.assertTrue(c["messages"][0]["content"].startswith("Below is one page of a tabletop RPG rulebook"))
        self.assertIn("\n1 ", c["messages"][0]["content"])
        cache = self.ev2 / "chunks-llm.jsonl"
        self.assertEqual(len(cache.read_text(encoding="utf-8").strip().split("\n")), len(self.paginas))
        saida = perguntas._jsonl(self.tool / "indices" / "chunks-llm.jsonl")
        self.assertTrue(all(set(x) >= {"doc", "paginas", "texto"} for x in saida))
        n, linhas = len(self.api.chamadas), len(self.livro())
        rc, out, err = self.run_lab("chunk-llm")
        self.assertEqual(rc, 0, err)
        self.assertEqual((len(self.api.chamadas), len(self.livro())), (n, linhas))
        self.assertTrue(all(l["slice"] == "S4" and l["comando"] == "chunk-llm" for l in self.livro()))
        self.assertNotIn(KEY, self.tudo_no_dev())

    def test_T108_AC17_sem_chave_ou_trava_de_gasto_sai_antes_de_chamar(self):
        """T-108: no key -> 2; ledger at the dev limit -> 4 with the estimate printed first; 0 calls; the chunker does not wait for the round trip report"""
        (self.ev2 / "s3-r2-fumaca.md").write_text("round trip acima de 0,5 s\n", encoding="utf-8")
        with open(self.ev2 / "gasto.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": "x", "id": "c9999", "estado": "fechada", "comando": "outro", "slice": "S3", "modelo": "m", "tokens_est": 1,
                                "usd_est": 0.6, "tokens_api": 1, "usd_real": 0.6}) + "\n")
        rc, out, err = self.run_lab("chunk-llm")
        self.assertEqual(rc, 4)
        self.assertIn("estimativa", out)
        self.assertEqual(self.api.chats(), [])
        os.environ.pop("LAB_API_KEY")
        self.assertEqual(self.run_lab("chunk-llm")[0], 2)

    def test_T109_AC17_bloqueio_do_round_trip_nao_para_o_chunker(self):
        """T-109: with the smoke report saying `round trip acima de 0,5 s`, chunk-llm still runs"""
        ticks = iter(i * 0.7 for i in range(10000))
        self.api_r2.RELOGIO = lambda: next(ticks)
        self.assertEqual(self.run_lab("fumaca-api")[0], 0)
        self.assertIn("round trip acima de 0,5 s", (self.ev2 / "s3-r2-fumaca.md").read_text(encoding="utf-8"))
        self.api.resposta = "[2]"
        self.assertEqual(self.run_lab("chunk-llm")[0], 0)
        self.assertGreater(len(self.api.chats()), 0)

    def test_T110_AC18_braco_llm_local_hibrido_mede_e_relata(self):
        """T-110: `indexar --chunk llm` then `avaliar-r2 --braco llm:local:hibrido` -> s4-r2-chunker.md with chunks, words p50/max, fallback, US$ of chunk-llm, paired gain; no S3 embedder -> no API arm"""
        self.api.resposta = "[2]"
        self.assertEqual(self.run_lab("chunk-llm")[0], 0)
        self.assertEqual(self.run_lab("avaliar-r2", "--braco", "llm:local:hibrido")[0], 2)  # `indexar --chunk llm` is missing
        self.assertEqual(self.run_lab("indexar", "--chunk", "llm", "--busca", "hibrido")[0], 0)
        rc, out, err = self.run_lab("avaliar-r2", "--braco", "llm:local:hibrido")
        self.assertEqual(rc, 0, err)
        t = (self.ev2 / "s4-r2-chunker.md").read_text(encoding="utf-8")
        for trecho in ("llm:local:hibrido", "n=83", "hit@5", "IC 95% Wilson", "MRR@10", "p50", "p95", "RSS", "| en |", "| pt |", "ganho sobre `base`",
                       "trechos:", "palavras por trecho", "fallback:", "US$ estimado", "US$ real", "chunk-llm"):
            self.assertIn(trecho, t)
        self.assertTrue(t.rstrip().endswith("veredito: humano"))
        d = json.loads((self.ev2 / "dev-r2.json").read_text(encoding="utf-8"))
        self.assertEqual(len(d["llm:local:hibrido"]["perguntas"]), 83)
        self.assertEqual(self.run_lab("avaliar-r2", "--braco", "llm:local:vetor", "--split", "final")[0], 2)
        self.assertEqual(self.run_lab("avaliar-r2", "--braco", "llm:Modelo/X:hibrido")[0], 2)


if __name__ == "__main__":
    import unittest
    unittest.main()
