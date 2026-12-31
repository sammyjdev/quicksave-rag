"""Round 2: 33 new Portuguese questions in dev and the baseline, at no cost."""
import csv, hashlib, json, os, unittest
from unittest import mock
import embed, gasto, perguntas
from tests.test_s2_perguntas import Base, texto_pagina
from tests.test_s4_vetor import FakeEmb

CADEIA_R2 = "rodada-2"
CADEIA_R1 = "rodada-1"


class BaseR2(Base):
    def setUp(self):
        super().setUp()
        # the fake prices are dated 2026-12-21: without this the Gate turns red on any other day (on 2026-12-22 that was 16 failures)
        p = mock.patch.object(gasto, "hoje_sp", return_value="2026-12-21"); p.start(); self.addCleanup(p.stop)
        self.ev2 = self.base / "evidence" / "lab-rag-r2"
        # a large 3rd doc, every page with the same sentence: an anchor there has 500 gold pages
        self.comum = "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu"
        with open(self.corpus / "texto" / "srd-c.jsonl", "w", encoding="utf-8") as f:
            for p in range(1, 501):
                t = self.comum + " " + texto_pagina("srd-c", p, 70) if p % 7 else "curta"
                f.write(json.dumps({"doc": "srd-c", "pagina": p, "texto": t}) + "\n")

    def r1(self, ancora_ruim=True):
        def acerta(linhas):
            for l in linhas:
                l["pergunta"] = l["ancora"]
            if ancora_ruim:  # an extra line only for the gold: it skips the check
                linhas.append({"id": "q999", "doc": "srd-c", "pagina": 1, "lingua": "en", "divisao": "dev", "pergunta": "x",
                               "resposta": "y", "ancora": self.comum})
        self.escrever_perguntas(acerta)
        sha = hashlib.sha256((self.ev / "perguntas" / "perguntas.jsonl").read_bytes()).hexdigest()
        st = self.base / "cadeias" / CADEIA_R1; st.mkdir(parents=True, exist_ok=True)
        (st / "STATE.md").write_text(f"perguntas sha256 {sha}\n", encoding="utf-8")

    def sorteio_r2(self):
        self.assertEqual(self.run_lab("sortear-r2")[0], 0)
        with open(self.ev2 / "sorteio-r2.csv", encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f))

    def perguntas_r2(self, mut=None):
        rows = self.sorteio_r2()
        linhas = []
        for r in rows:
            ws = perguntas.pagina_texto(self.corpus, r["doc"], int(r["pagina"])).split()
            linhas.append({"id": f"r2q{int(r['n']):03d}", "doc": r["doc"], "pagina": int(r["pagina"]), "lingua": "pt", "divisao": "dev",
                           "pergunta": " ".join(ws[10:18]), "resposta": "uma resposta curta", "ancora": " ".join(ws[10:18])})
        if mut:
            mut(linhas)
        (self.ev2 / "perguntas-r2-dev.jsonl").write_text("".join(json.dumps(l, ensure_ascii=False) + "\n" for l in linhas), encoding="utf-8")
        return linhas

    def gravar_sha_r2(self):
        sha = hashlib.sha256((self.ev2 / "perguntas-r2-dev.jsonl").read_bytes()).hexdigest()
        st = self.base / "cadeias" / CADEIA_R2; st.mkdir(parents=True, exist_ok=True)
        with open(st / "STATE.md", "a", encoding="utf-8") as f:
            f.write(f"perguntas-r2 sha256 {sha}\n")
        return sha


class TestConferirR2(BaseR2):
    def caso_T89_AC11_ok_imprime_resumo_e_sha(self):
        """T-89: 33 lines ids r2q001..r2q033 pass -> 'ok 33 (dev 33; pt 33)' and the sha256"""
        self.r1(False); self.perguntas_r2()
        rc, out, err = self.run_lab("conferir-r2")
        self.assertEqual(rc, 0, err)
        self.assertIn("ok 33 (dev 33; pt 33)", out)
        self.assertIn(hashlib.sha256((self.ev2 / "perguntas-r2-dev.jsonl").read_bytes()).hexdigest(), out)


class TestAvaliarBase(BaseR2):
    def setUp(self):
        super().setUp()
        embed.FACTORY = lambda modelos: FakeEmb()
        self.addCleanup(lambda: setattr(embed, "FACTORY", None))
        os.environ.pop("LAB_API_KEY", None)

    def preparar(self, sha_r2=True):
        self.r1(False)
        self.perguntas_r2()
        if sha_r2:
            self.gravar_sha_r2()
        self.assertEqual(self.run_lab("indexar", "--chunk", "pagina", "--busca", "hibrido")[0], 0)


    def caso_T94_AC13_split_final_sai_2_e_nao_pontua(self):
        """T-94: --split final -> exit 2 and nothing written"""
        self.preparar()
        rc, out, err = self.run_lab("avaliar-r2", "--braco", "base", "--split", "final")
        self.assertEqual(rc, 2)
        self.assertFalse((self.ev2 / "s2-r2-base.md").exists())

    def caso_T95_AC11_sem_a_linha_de_sha_no_state_avaliar_sai_2(self):
        """T-95: without the `perguntas-r2 sha256` line in the chain state file (or with a stale one) avaliar-r2 exits 2"""
        self.preparar(sha_r2=False)
        self.assertEqual(self.run_lab("avaliar-r2", "--braco", "base")[0], 2)
        self.gravar_sha_r2()
        self.assertEqual(self.run_lab("avaliar-r2", "--braco", "base")[0], 0)
        (self.ev2 / "perguntas-r2-dev.jsonl").write_text((self.ev2 / "perguntas-r2-dev.jsonl").read_text().replace("resposta curta", "resposta curta x"), encoding="utf-8")
        self.assertEqual(self.run_lab("avaliar-r2", "--braco", "base")[0], 2)


if __name__ == "__main__":
    unittest.main()
