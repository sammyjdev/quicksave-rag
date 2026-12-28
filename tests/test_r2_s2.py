"""Round 2: 33 new Portuguese questions in dev and the baseline, at no cost."""
import csv, hashlib, json, os, unittest
from unittest import mock
from pathlib import Path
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


class TestSortearR2(BaseR2):
    def test_T88_AC10_33_paginas_fora_das_150_e_do_ouro_e_igual_byte_a_byte(self):
        """T-88: 33 distinct pages >=400 chars, none of the 150 drawn, none a gold page of the 150 questions, all pt/dev, same bytes twice"""
        self.r1()
        rows = self.sorteio_r2()
        self.assertEqual(len(rows), 33)
        self.assertEqual(list(rows[0]), ["n", "doc", "pagina", "lingua", "divisao"])
        self.assertEqual({(r["lingua"], r["divisao"]) for r in rows}, {("pt", "dev")})
        pares = {(r["doc"], int(r["pagina"])) for r in rows}
        self.assertEqual(len(pares), 33)
        r1 = {(r["doc"], int(r["pagina"])) for r in self.sorteio()}
        self.assertFalse(pares & r1)
        self.assertFalse({p for p in pares if p[0] == "srd-c"})  # gold of the common anchor: 500 pages left out
        for d, p in pares:
            self.assertGreaterEqual(len(perguntas.pagina_texto(self.corpus, d, p).strip()), 400)
        a = (self.ev2 / "sorteio-r2.csv").read_bytes()
        (self.ev2 / "sorteio-r2.csv").unlink()
        self.sorteio_r2()
        self.assertEqual(a, (self.ev2 / "sorteio-r2.csv").read_bytes())


class TestConferirR2(BaseR2):
    def test_T89_AC11_ok_imprime_resumo_e_sha(self):
        """T-89: 33 lines ids r2q001..r2q033 pass -> 'ok 33 (dev 33; pt 33)' and the sha256"""
        self.r1(False); self.perguntas_r2()
        rc, out, err = self.run_lab("conferir-r2")
        self.assertEqual(rc, 0, err)
        self.assertIn("ok 33 (dev 33; pt 33)", out)
        self.assertIn(hashlib.sha256((self.ev2 / "perguntas-r2-dev.jsonl").read_bytes()).hexdigest(), out)

    def test_T90_AC11_primeira_linha_ruim_sai_2_com_o_motivo(self):
        """T-90: bad id, 31-word answer, anchor of 5 words and a gold page shared with a `final` question -> exit 2 naming the line"""
        self.r1(False)
        def id_ruim(ls): ls[3]["id"] = "r2q099"
        def resposta_longa(ls): ls[5]["resposta"] = " ".join(["p"] * 31)
        def ancora_curta(ls): ls[7]["ancora"] = " ".join(ls[7]["ancora"].split()[:5])
        for mut, quem in ((id_ruim, "r2q004"), (resposta_longa, "r2q006"), (ancora_curta, "r2q008")):
            self.perguntas_r2(mut)
            rc, out, err = self.run_lab("conferir-r2")
            self.assertEqual(rc, 2)
            self.assertIn(quem, err)
        # shared gold: the anchor of a round 1 `final` question now sits on the page of r2q001
        self.perguntas_r2()
        pj = self.ev / "perguntas" / "perguntas.jsonl"
        ls = perguntas._jsonl(pj)
        alvo = perguntas._jsonl(self.ev2 / "perguntas-r2-dev.jsonl")[0]["ancora"]
        k = next(i for i, l in enumerate(ls) if l["divisao"] == "final")
        ls[k]["ancora"] = alvo
        pj.write_text("".join(json.dumps(l, ensure_ascii=False) + "\n" for l in ls), encoding="utf-8")
        rc, out, err = self.run_lab("conferir-r2")
        self.assertEqual(rc, 2)
        self.assertIn("r2q001", err)
        self.assertIn("final", err)

    def test_T91_AC11_menos_de_33_linhas_sai_2(self):
        """T-91: 32 lines -> exit 2"""
        self.r1(False); self.perguntas_r2(lambda ls: ls.pop())
        self.assertEqual(self.run_lab("conferir-r2")[0], 2)


class TestAmostraR2(BaseR2):
    def test_T92_AC12_amostra_de_10_e_fechar_com_wilson(self):
        """T-92: 10 of the 33 drawn by Random(20261222); --fechar prints `'amostra revisor r2: k/10 ok'` with the Wilson interval"""
        self.r1(False); self.perguntas_r2()
        self.assertEqual(self.run_lab("amostra-revisor-r2")[0], 0)
        f = self.ev2 / "amostra-revisor-r2.csv"
        with open(f, encoding="utf-8", newline="") as h:
            rows = list(csv.DictReader(h))
        self.assertEqual(list(rows[0]), ["id", "pergunta", "resposta", "doc", "pagina", "veredito"])
        self.assertEqual(len(rows), 10)
        import random
        esperado = random.Random(20261222).sample([f"r2q{i:03d}" for i in range(1, 34)], 10)
        self.assertEqual([r["id"] for r in rows], esperado)
        rc, out, err = self.run_lab("amostra-revisor-r2", "--fechar")
        self.assertEqual(rc, 2)  # empty verdicts
        txt = f.read_text(encoding="utf-8").replace(",\n", ",ok\n") if False else None
        with open(f, "w", encoding="utf-8", newline="") as h:
            w = csv.writer(h, lineterminator="\n"); w.writerow(["id", "pergunta", "resposta", "doc", "pagina", "veredito"])
            for i, r in enumerate(rows):
                w.writerow([r["id"], r["pergunta"], r["resposta"], r["doc"], r["pagina"], "ok" if i < 9 else "nao"])
        rc, out, err = self.run_lab("amostra-revisor-r2", "--fechar")
        self.assertEqual(rc, 0, err)
        self.assertIn("amostra revisor r2: 9/10 ok", out)
        self.assertIn("IC 95%", out)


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

    def test_T93_AC13_base_mede_83_perguntas_com_en_pt_p95_e_rss(self):
        """T-93: `avaliar-r2` `--braco base` scores `pagina+hibrido` on 50 dev + 33 new (en 33, pt 50), writes s2-r2-base.md with n, hit@5 Wilson, MRR@10, p50, p95, RSS"""
        self.preparar()
        rc, out, err = self.run_lab("avaliar-r2", "--braco", "base")
        self.assertEqual(rc, 0, err)
        t = (self.ev2 / "s2-r2-base.md").read_text(encoding="utf-8")
        for trecho in ("n=83", "hit@5", "IC 95% Wilson", "MRR@10", "p50", "p95", "RSS", "| en | 33 |", "| pt | 50 |", "2 de aquecimento"):
            self.assertIn(trecho, t)
        self.assertTrue(t.rstrip().endswith("veredito: humano"))
        dados = json.loads((self.ev2 / "dev-r2.json").read_text(encoding="utf-8"))
        self.assertEqual(len(dados["base"]["perguntas"]), 83)
        self.assertEqual(sum(r["hit"] for r in dados["base"]["perguntas"]), 83)  # question = anchor, the fake finds all of them

    def test_T94_AC13_split_final_sai_2_e_nao_pontua(self):
        """T-94: --split final -> exit 2 and nothing written"""
        self.preparar()
        rc, out, err = self.run_lab("avaliar-r2", "--braco", "base", "--split", "final")
        self.assertEqual(rc, 2)
        self.assertFalse((self.ev2 / "s2-r2-base.md").exists())

    def test_T95_AC11_sem_a_linha_de_sha_no_state_avaliar_sai_2(self):
        """T-95: without the `perguntas-r2 sha256` line in the chain state file (or with a stale one) avaliar-r2 exits 2"""
        self.preparar(sha_r2=False)
        self.assertEqual(self.run_lab("avaliar-r2", "--braco", "base")[0], 2)
        self.gravar_sha_r2()
        self.assertEqual(self.run_lab("avaliar-r2", "--braco", "base")[0], 0)
        (self.ev2 / "perguntas-r2-dev.jsonl").write_text((self.ev2 / "perguntas-r2-dev.jsonl").read_text().replace("resposta curta", "resposta curta x"), encoding="utf-8")
        self.assertEqual(self.run_lab("avaliar-r2", "--braco", "base")[0], 2)


if __name__ == "__main__":
    unittest.main()
