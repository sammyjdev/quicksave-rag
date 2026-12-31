"""Round 2: LLM chunker. Fake sender, no network."""
import json, os
import perguntas
from tests.test_r2_s3 import BaseS3, FakeApi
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

    def caso_T104_AC17_resposta_valida_corta_nas_linhas_e_linha_1_sempre_abre(self):
        """T-104: 10 lines, reply [4, 8] -> chunks 1-3, 4-7, 8-10, fallback False; [1, 5] does not duplicate line 1; [] = one chunk"""
        cs, fb = chunker.cortar(self.L10, "[4, 8]")
        self.assertFalse(fb)
        self.assertEqual(cs, ["linha 1 linha 2 linha 3", "linha 4 linha 5 linha 6 linha 7", "linha 8 linha 9 linha 10"])
        cs, fb = chunker.cortar(self.L10, " [1, 5]\n")
        self.assertEqual((len(cs), fb), (2, False))
        cs, fb = chunker.cortar(self.L10, "[]")
        self.assertEqual((len(cs), fb), (1, False))

    def caso_T105_AC17_resposta_invalida_vira_pagina_inteira_e_conta_fallback(self):
        """T-105: `ok`, non-increasing, out of range, bool, float, non-list -> one chunk and fallback True"""
        for r in ("ok", "[4, 4]", "[8, 4]", "[0, 3]", "[11]", "[true]", "[2.5]", '{"a": 1}', "", "[4, 8] depois"):
            cs, fb = chunker.cortar(self.L10, r)
            self.assertTrue(fb, r)
            self.assertEqual(cs, [" ".join(self.L10)], r)

    def caso_T106_AC17_trecho_acima_de_400_palavras_parte_em_400(self):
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


    def caso_T108_AC17_sem_chave_ou_trava_de_gasto_sai_antes_de_chamar(self):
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


if __name__ == "__main__":
    import unittest
    unittest.main()
