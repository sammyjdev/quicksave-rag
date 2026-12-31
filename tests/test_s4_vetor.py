import hashlib, json, math, tempfile, unittest, os
from pathlib import Path
import numpy as np
import lab, busca, embed, ganho, metas, avaliacao
from tests.test_s2_perguntas import Base as BaseS2


class FakeEmb:
    DIM = 4096
    def _v(self, t):
        v = np.zeros(self.DIM, dtype=np.float32)
        for w in busca.tokens(t):
            v[int(hashlib.md5(w.encode()).hexdigest(), 16) % self.DIM] += 1
        n = np.linalg.norm(v)
        return v / n if n else v
    def passagens(self, textos):
        return np.stack([self._v(t) for t in textos])
    def consulta(self, t):
        return self._v(t)


class TestModelo(unittest.TestCase):
    def montar(self, d, sha=None, linha=True):
        pasta = Path(d) / "meu-modelo@123abc"; pasta.mkdir(parents=True)
        (pasta / "model.safetensors").write_bytes(b"pesos de mentira")
        real = hashlib.sha256(b"pesos de mentira").hexdigest()
        t = "| nome | revisão | licença | parâmetros | uso | sha256 |\n|---|---|---|---|---|---|\n"
        if linha:
            t += f"| meu-modelo | 123abc | MIT | 100 M | vetor | {sha or real} |\n"
        (Path(d) / "MODELOS.md").write_text(t, encoding="utf-8")

    def caso_T43_AC15_so_carrega_modelo_listado_com_sha_conferido(self):
        """T-43: model must be listed in `MODELOS.md` with matching weight sha256, else ModeloError"""
        with tempfile.TemporaryDirectory() as d:
            self.montar(d)
            self.assertEqual(embed.verificar(Path(d), "meu-modelo", "123abc").name, "meu-modelo@123abc")
        with tempfile.TemporaryDirectory() as d:
            self.montar(d, sha="0" * 64)
            with self.assertRaises(embed.ModeloError):
                embed.verificar(Path(d), "meu-modelo", "123abc")
        with tempfile.TemporaryDirectory() as d:
            self.montar(d, linha=False)
            with self.assertRaises(embed.ModeloError):
                embed.verificar(Path(d), "meu-modelo", "123abc")

    def caso_T44_AC15_rrf_k60(self):
        """T-44: 1st in BM25 and 3rd in vector -> 1/61 + 1/63"""
        bm = [("d", 1), ("d", 2), ("d", 3)]
        ve = [("d", 9), ("d", 8), ("d", 1)]
        r = busca.rrf([bm, ve])
        self.assertEqual(r[0], ("d", 1))
        pontos = busca.rrf_pontos([bm, ve])
        self.assertAlmostEqual(pontos[("d", 1)], 1 / 61 + 1 / 63, places=12)
        self.assertEqual(busca.RRF_K, 60)


class TestMedidas(unittest.TestCase):
    def caso_T45_AC16_percentil_por_posto_mais_proximo(self):
        """T-45: p50 and p95 by nearest rank"""
        xs = list(range(1, 101))
        self.assertEqual(avaliacao.percentil(xs, 50), 50)
        self.assertEqual(avaliacao.percentil(xs, 95), 95)
        self.assertEqual(avaliacao.percentil([3, 1, 2], 50), 2)
        self.assertEqual(avaliacao.percentil([5.0], 95), 5.0)

    def caso_T46_AC17_ganho_bootstrap_pareado_semente_fixa(self):
        """T-46: paired percentile bootstrap, 10000 resamples, seed 20261221"""
        a = [0] * 50
        b = [1] * 20 + [0] * 30
        g, lo, hi = ganho.bootstrap(a, b)
        self.assertAlmostEqual(g, 0.4)
        self.assertGreater(lo, 0)
        self.assertEqual(ganho.bootstrap(a, b), (g, lo, hi))  # same seed, same result
        g0, lo0, hi0 = ganho.bootstrap(a, a)
        self.assertEqual((g0, lo0, hi0), (0, 0, 0))
        self.assertEqual((ganho.N_REAMOSTRAS, ganho.SEMENTE), (10000, 20261221))
        g2, lo2, hi2 = ganho.bootstrap([1, 0] * 25, [0, 1] * 25)  # 25 questions in favor of each side
        self.assertEqual(g2, 0)
        self.assertLess(lo2, 0)
        self.assertGreater(hi2, 0)


class TestMetas(unittest.TestCase):
    pass


class TestEndToEnd(BaseS2):
    def setUp(self):
        super().setUp()
        embed.FACTORY = lambda modelos: FakeEmb()
        self.addCleanup(lambda: setattr(embed, "FACTORY", None))
        os.environ.pop("LAB_RAG_API_KEY", None)

    def preparar(self):
        def acerta(linhas):
            for l in linhas:
                l["pergunta"] = l["ancora"]
        self.escrever_perguntas(acerta)
        sha = hashlib.sha256((self.ev / "perguntas" / "perguntas.jsonl").read_bytes()).hexdigest()
        st = self.base / "cadeias" / "rodada-1"; st.mkdir(parents=True)
        (st / "STATE.md").write_text(f"perguntas sha256 {sha}\n", encoding="utf-8")


    def caso_T49_AC15_hibrido_e_ganho_pareado(self):
        """T-49: `hibrido` runs; `ganho` prints gain, CI and n; unknown config -> exit 2"""
        self.preparar()
        for busca_ in ("bm25", "hibrido"):
            self.assertEqual(self.run_lab("indexar", "--chunk", "pagina", "--busca", busca_)[0], 0)
            rc, _, err = self.run_lab("avaliar", "--split", "dev", "--busca", busca_, "--chunk", "pagina")
            self.assertEqual(rc, 0, err)
        rc, out, err = self.run_lab("ganho", "pagina+bm25", "pagina+hibrido", "--split", "dev")
        self.assertEqual(rc, 0, err)
        self.assertIn("ganho hit@5 (B - A)", out)
        self.assertIn("IC 95%: [", out)
        self.assertIn("n=50", out)
        self.assertEqual(self.run_lab("ganho", "pagina+bm25", "fixo+vetor", "--split", "dev")[0], 2)
        self.assertEqual(self.run_lab("ganho", "pagina+bm25", "pagina+hibrido", "--split", "final")[0], 2)

