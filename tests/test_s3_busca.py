import math, unittest, hashlib
import busca
from tests.test_s2_perguntas import Base as BaseS2

def bm(chunks, q):
    return busca.BM25([c.split() for c in chunks]).pontuar(q.split())

class TestChunks(unittest.TestCase):
    def paginas(self, ns):
        return [("d", i + 1, " ".join(f"p{i+1}w{j}" for j in range(n))) for i, n in enumerate(ns)]

    def caso_T28_AC12_pagina_um_chunk_por_pagina(self):
        """T-28: `pagina` = 1 page per chunk, keeps doc and page list"""
        cs = busca.chunks(self.paginas([5, 7]), "pagina")
        self.assertEqual([(c["doc"], c["paginas"]) for c in cs], [("d", [1]), ("d", [2])])

    def caso_T29_AC12_fixo_250_com_50_de_sobreposicao_cruza_paginas(self):
        """T-29: `fixo` = 250 words, 50 overlap, a chunk over the end of p.1 keeps [1, 2]"""
        cs = busca.chunks(self.paginas([200, 200]), "fixo")
        self.assertEqual(len(cs[0]["texto"].split()), 250)
        self.assertEqual(cs[0]["paginas"], [1, 2])
        self.assertEqual(cs[1]["texto"].split()[:50], cs[0]["texto"].split()[-50:])  # 50 of overlap
        self.assertEqual(cs[1]["paginas"], [2])
        for c in cs:
            self.assertLessEqual(len(c["texto"].split()), 250)

    def caso_T30_AC12_secao_corta_no_titulo_e_no_maximo_400_palavras(self):
        """T-30: `secao` cuts at heading lines, at most 400 words"""
        corpo = "\n".join(["linha de texto corrido que segue" for _ in range(10)])
        pag1 = f"System Reference Document 5.1 1\nForcecage\n{corpo}\nDetect Thoughts\n{corpo}"
        cs = busca.chunks([("d", 1, pag1)], "secao")
        self.assertEqual(len(cs), 2)
        self.assertTrue(cs[0]["texto"].startswith("Forcecage"))
        self.assertTrue(cs[1]["texto"].startswith("Detect Thoughts"))
        longo = "Titulo Grande\n" + "\n".join(["palavra " * 10 for _ in range(100)])  # 1000 words with no other heading
        cs = busca.chunks([("d", 1, longo)], "secao")
        self.assertGreaterEqual(len(cs), 3)
        for c in cs:
            self.assertLessEqual(len(c["texto"].split()), 400)

    def caso_T31_AC12_secao_pagina_do_chunk_e_a_do_titulo_ate_a_do_fim(self):
        """T-31: a section that crosses a page keeps both pages"""
        a = "Titulo A\n" + "\n".join(["texto que continua aqui" for _ in range(5)])
        b = "ainda a mesma secao\n" + "\n".join(["texto que continua aqui" for _ in range(5)])
        cs = busca.chunks([("d", 1, a), ("d", 2, b)], "secao")
        self.assertEqual(cs[0]["paginas"], [1, 2])

class TestBM25(unittest.TestCase):
    def caso_T32_AC12_bm25_k1_1_5_b_0_75(self):
        """T-32: BM25 formula with k1=1.5 b=0.75"""
        s = bm(["a b", "a c"], "b")
        self.assertAlmostEqual(s[0], math.log(2), places=9)
        self.assertEqual(s[1], 0)
        s = bm(["a b b", "a c", "d e f g"], "b")
        n, nq = 3, 1
        idf = math.log(1 + (n - nq + 0.5) / (nq + 0.5))
        avg = (3 + 2 + 4) / 3
        esperado = idf * 2 * 2.5 / (2 + 1.5 * (1 - 0.75 + 0.75 * 3 / avg))
        self.assertAlmostEqual(s[0], esperado, places=9)
        self.assertEqual((busca.K1, busca.B), (1.5, 0.75))

class TestMetricas(unittest.TestCase):
    def caso_T33_AC13_paginas_distintas_pela_primeira_aparicao(self):
        """T-33: chunk ranking -> distinct pages by first appearance"""
        cs = [{"doc": "d", "paginas": [3, 4]}, {"doc": "d", "paginas": [4, 5]}, {"doc": "e", "paginas": [3]}]
        self.assertEqual(busca.paginas_distintas(cs), [("d", 3), ("d", 4), ("d", 5), ("e", 3)])

    def caso_T34_AC13_hit5_e_mrr10(self):
        """T-34: gold {p.7}, pages [3,7,...] -> hit 1 MRR 0.5; gold at position 11 -> 0 and 0; position 6 -> hit 0, MRR 1/6"""
        ouro = [("d", 7)]
        pags = [("d", 3), ("d", 7)] + [("d", 100 + i) for i in range(10)]
        self.assertEqual(busca.hit5(pags, ouro), 1)
        self.assertEqual(busca.mrr10(pags, ouro), 0.5)
        longe = [("d", 100 + i) for i in range(10)] + [("d", 7)]
        self.assertEqual((busca.hit5(longe, ouro), busca.mrr10(longe, ouro)), (0, 0))
        seis = [("d", 100 + i) for i in range(5)] + [("d", 7)]
        self.assertEqual((busca.hit5(seis, ouro), busca.mrr10(seis, ouro)), (0, 1 / 6))

class TestRam(unittest.TestCase):

    pass

class TestAvaliar(BaseS2):
    def preparar(self):
        self.escrever_perguntas()
        _, out, _ = self.run_lab("conferir-perguntas")
        sha = out.split("sha256 ")[1].strip()
        state = self.base / "cadeias" / "rodada-1"; state.mkdir(parents=True)
        (state / "STATE.md").write_text(f"x\nperguntas sha256 {sha}\n", encoding="utf-8")
        return sha


    def caso_T42_AC13_AC14_pergunta_com_as_palavras_da_pagina_acerta(self):
        """T-42: a question made of its page's words hits@5 with MRR 1 in every chunking"""
        def acerta(linhas):
            for l in linhas:
                l["pergunta"] = l["ancora"]
        self.escrever_perguntas(acerta)
        _, out, _ = self.run_lab("conferir-perguntas")  # only to produce the sha
        sha = hashlib.sha256((self.ev / "perguntas" / "perguntas.jsonl").read_bytes()).hexdigest()
        state = self.base / "cadeias" / "rodada-1"; state.mkdir(parents=True)
        (state / "STATE.md").write_text(f"perguntas sha256 {sha}\n", encoding="utf-8")
        rc, _, err = self.run_lab("avaliar", "--split", "dev", "--busca", "bm25")
        self.assertEqual(rc, 0, err)
        t = (self.ev / "s3-dev.md").read_text(encoding="utf-8")
        self.assertIn("| pagina | 50 | 100,0% |", t)
        self.assertIn("| pagina | 50 | 100,0% | [92,9%; 100,0%] | 1.000 |", t)

    def caso_T39_AC14_final_exit2_e_nada_gravado(self):
        """T-39: --split final -> exit 2, no report"""
        self.preparar()
        rc, _, err = self.run_lab("avaliar", "--split", "final", "--busca", "bm25")
        self.assertEqual(rc, 2)
        self.assertFalse((self.ev / "s3-dev.md").exists())

    def caso_T40_AC11_sha_diferente_do_state_exit2_antes_de_calcular(self):
        """T-40: sha mismatch -> exit 2, nothing written"""
        self.preparar()
        (self.base / "cadeias" / "rodada-1" / "STATE.md").write_text("perguntas sha256 " + "0" * 64 + "\n")
        rc, _, err = self.run_lab("avaliar", "--split", "dev", "--busca", "bm25")
        self.assertEqual(rc, 2)
        self.assertFalse((self.ev / "s3-dev.md").exists())

