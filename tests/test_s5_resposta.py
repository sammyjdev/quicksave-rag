import hashlib, json, os, subprocess, tempfile, unittest
from pathlib import Path
import numpy as np
import lab, busca, embed, rerank, gerar, resposta, escolha, gitcheck, avaliacao
from tests.test_s2_perguntas import Base as BaseS2


class FakeRerank:
    chamadas = []
    def pontuar(self, pergunta, textos):
        FakeRerank.chamadas.append(len(textos))
        q = set(busca.tokens(pergunta))
        return [float(len(q & set(busca.tokens(t)))) for t in textos]


class FakeGer:
    saida = "Isto é a resposta [srd-a p.3] [srd-z p.9]"
    prompts = []
    def gerar(self, prompt):
        FakeGer.prompts.append(prompt)
        return FakeGer.saida


def git(d, *a):
    return subprocess.run(["git", "-C", str(d), *a], check=True, capture_output=True, text=True).stdout


class TestResposta(unittest.TestCase):
    def test_T52_AC20_limita_a_80_palavras_e_termina_em_citacoes(self):
        """T-52: at most 80 words, ends with the citations [<doc> p.<n>]"""
        txt = " ".join(f"w{i}" for i in range(200)) + " [srd-a p.3] [srd-b p.4]"
        r = resposta.limitar(txt)
        self.assertLessEqual(len(r.split()), 80)
        self.assertTrue(r.endswith("[srd-a p.3] [srd-b p.4]"))
        self.assertEqual(resposta.citacoes(r), [("srd-a", 3), ("srd-b", 4)])
        self.assertEqual(resposta.limitar("curta [srd-a p.1]"), "curta [srd-a p.1]")

    def test_T53_AC20_extrativo_cita_a_primeira_pagina_do_top1(self):
        """T-53: arm `extrativo` = window of the top-1 chunk, cites its first page"""
        c = {"doc": "srd-a", "paginas": [7, 8], "texto": " ".join(["x"] * 100 + ["alvo", "unico", "aqui"] + ["y"] * 100)}
        r = resposta.extrativo([c], "alvo unico")
        self.assertIn("alvo unico", r)
        self.assertTrue(r.endswith("[srd-a p.7]"))
        self.assertLessEqual(len(r.split()), 80)

    def test_T54_AC22_escolha_maior_hit5_com_limites_e_desempate_por_p95(self):
        """T-54: highest hit@5 among p95 <= 0.5 s and RAM <= 1.5 GiB, ties by lower p95"""
        g = 2**30
        cand = [
            {"cfg": "a", "hit5": 0.70, "p95": 0.30, "ram": 1 * g},
            {"cfg": "b", "hit5": 0.80, "p95": 0.60, "ram": 1 * g},      # too slow
            {"cfg": "c", "hit5": 0.74, "p95": 0.20, "ram": 2 * g},      # too much RAM
            {"cfg": "d", "hit5": 0.74, "p95": 0.40, "ram": 1 * g},
            {"cfg": "e", "hit5": 0.74, "p95": 0.10, "ram": 1 * g},
        ]
        self.assertEqual(escolha.escolher(cand)["cfg"], "e")
        self.assertIsNone(escolha.escolher([cand[1], cand[2]]))


class TestGit(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.d = Path(self.tmp.name)
        git(self.d, "init", "-q"); git(self.d, "config", "user.email", "t@t"); git(self.d, "config", "user.name", "t")
        (self.d / ".gitignore").write_text("indices/\n*.pyc\n"); (self.d / "a.py").write_text("x = 1\n")
        (self.d / "sub").mkdir(); (self.d / "sub" / "b.py").write_text("y = 2\n")
        git(self.d, "add", "-A"); git(self.d, "commit", "-q", "-m", "um")
    def tearDown(self):
        self.tmp.cleanup()

    def test_T55_AC23_arvore_limpa_suja_e_arquivo_no_ultimo_commit(self):
        """T-55: clean tree ok; modified, staged, untracked files make it dirty; ignored files do not; file in last commit"""
        self.assertEqual(gitcheck.alteracoes(self.d), [])
        (self.d / "indices").mkdir(); (self.d / "indices" / "x.json").write_text("{}")
        (self.d / "sub" / "c.pyc").write_text("")
        self.assertEqual(gitcheck.alteracoes(self.d), [])
        (self.d / "a.py").write_text("x = 2\n")
        self.assertEqual(gitcheck.alteracoes(self.d), ["a.py"])
        git(self.d, "add", "a.py")
        self.assertEqual(gitcheck.alteracoes(self.d), ["a.py"])
        git(self.d, "commit", "-q", "-m", "dois")
        (self.d / "novo.txt").write_text("n")
        self.assertEqual(gitcheck.alteracoes(self.d), ["novo.txt"])
        self.assertFalse(gitcheck.no_ultimo_commit(self.d, "novo.txt"))
        git(self.d, "add", "-A"); git(self.d, "commit", "-q", "-m", "tres")
        self.assertTrue(gitcheck.no_ultimo_commit(self.d, "novo.txt"))
        self.assertTrue(gitcheck.no_ultimo_commit(self.d, "sub/b.py"))
        (self.d / "novo.txt").write_text("mudou")
        self.assertFalse(gitcheck.no_ultimo_commit(self.d, "novo.txt"))


class TestEndToEnd(BaseS2):
    def setUp(self):
        super().setUp()
        embed.FACTORY = None
        rerank.FACTORY = lambda modelos: FakeRerank()
        gerar.FACTORY = lambda modelos: FakeGer()
        FakeRerank.chamadas = []; FakeGer.prompts = []
        self.addCleanup(lambda: (setattr(rerank, "FACTORY", None), setattr(gerar, "FACTORY", None)))
        os.environ.pop("LAB_RAG_API_KEY", None)
        def acerta(linhas):
            for l in linhas:
                l["pergunta"] = l["ancora"]
        self.escrever_perguntas(acerta)
        sha = hashlib.sha256((self.ev / "perguntas" / "perguntas.jsonl").read_bytes()).hexdigest()
        st = self.base / "cadeias" / "rodada-1"; st.mkdir(parents=True)
        (st / "STATE.md").write_text(f"perguntas sha256 {sha}\n", encoding="utf-8")
        self.tool = self.base / "tools" / "lab-rag"

    def test_T56_AC19_rerank_top20_e_s5_dev_com_e_sem(self):
        """T-56: --rerank rescoring only the top 20 chunks; s5-dev.md has hit@5, MRR@10, p50, p95, RAM with and without"""
        self.assertEqual(self.run_lab("avaliar", "--split", "dev", "--busca", "bm25", "--chunk", "pagina")[0], 0)
        rc, _, err = self.run_lab("avaliar", "--split", "dev", "--busca", "bm25", "--chunk", "pagina", "--rerank")
        self.assertEqual(rc, 0, err)
        self.assertTrue(FakeRerank.chamadas and max(FakeRerank.chamadas) <= 20)
        t = (self.ev / "s5-dev.md").read_text(encoding="utf-8")
        for chave in ("sem", "com", "hit@5", "MRR@10", "p50", "p95", "RAM", "pagina", "bm25"):
            self.assertIn(chave, t)
        self.assertTrue(t.rstrip().endswith("veredito: humano"))

    def test_T57_AC20_responder_dois_bracos(self):
        """T-57: `responder --split dev` writes both arms; `citação certa`/`inventada`, p50, p95, RAM in s5-dev.md; final refused"""
        rc, _, err = self.run_lab("responder", "--split", "dev", "--busca", "bm25", "--chunk", "pagina")
        self.assertEqual(rc, 0, err)
        t = (self.ev / "s5-dev.md").read_text(encoding="utf-8")
        for chave in ("extrativo", "local", "citação certa", "citação inventada", "p50", "p95", "RAM"):
            self.assertIn(chave, t)
        linhas = [json.loads(l) for l in (self.ev / "s5-respostas-dev.jsonl").read_text(encoding="utf-8").split("\n") if l]
        self.assertEqual(len(linhas), 100)  # 50 questions × 2 arms
        for l in linhas:
            self.assertLessEqual(len(l["resposta"].split()), 80)
        ext = [l for l in linhas if l["braco"] == "extrativo"]
        self.assertTrue(all(l["inventada"] == 0 for l in ext))
        loc = [l for l in linhas if l["braco"] == "local"]
        self.assertTrue(all(l["inventada"] == 1 for l in loc))  # page 9 of srd-z is never in the context
        self.assertEqual(self.run_lab("responder", "--split", "final", "--busca", "bm25", "--chunk", "pagina")[0], 2)

    def test_T58_AC21_22_23_final_uma_vez_com_escolha_commitada(self):
        """T-58: final refuses when `escolha.json` is not committed, when the tree is dirty, and when final.md exists; once ok it scores final with both arms and says `não separa`"""
        rc, _, err = self.run_lab("final")
        self.assertEqual(rc, 2)  # no `escolha.json`
        self.assertEqual(self.run_lab("avaliar", "--split", "dev", "--busca", "bm25", "--chunk", "pagina")[0], 0)
        self.run_lab("escolher")
        e = json.loads((self.tool / "escolha.json").read_text(encoding="utf-8"))
        self.assertEqual((e["chunk"], e["busca"], e["rerank"]), ("pagina", "bm25", False))
        self.assertEqual(set(e["sha256"]), {"s3-dev.md", "s4-dev.md"})
        git(self.tool, "init", "-q"); git(self.tool, "config", "user.email", "t@t"); git(self.tool, "config", "user.name", "t")
        (self.tool / ".gitignore").write_text("indices/\nmodelos/\n")
        rc, _, err = self.run_lab("final")
        self.assertEqual(rc, 2)  # nothing committed yet
        self.assertFalse((self.ev / "final.md").exists())
        git(self.tool, "add", "-A"); git(self.tool, "commit", "-q", "-m", "escolha")
        (self.tool / "sujo.txt").write_text("x")
        rc, _, err = self.run_lab("final")
        self.assertEqual(rc, 2); self.assertIn("alterações", err)
        self.assertFalse((self.ev / "final.md").exists())
        (self.tool / "sujo.txt").unlink()
        rc, out, err = self.run_lab("final")
        self.assertEqual(rc, 0, err)
        t = (self.ev / "final.md").read_text(encoding="utf-8")
        for chave in ("hit@5", "IC 95%", "MRR@10", "en", "pt", "ganho hit@5 (B - A)", "p95", "RAM", "extrativo", "local",
                      "citação certa", "citação inventada", "não separa", "atinge", "n=100"):
            self.assertIn(chave, t)
        self.assertNotIn("| vence", t)
        self.assertTrue(t.rstrip().endswith("veredito: humano"))
        for proibido in ("aprovado", "reprovado", "seguir", "parar"):
            self.assertNotIn(proibido, t)
        antes = (self.ev / "final.md").read_bytes()
        rc, _, err = self.run_lab("final")
        self.assertEqual(rc, 2)
        self.assertEqual((self.ev / "final.md").read_bytes(), antes)
