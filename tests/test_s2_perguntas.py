import csv, hashlib, json, tempfile, unittest, io, contextlib
from pathlib import Path
import lab, perguntas, stats
normalizar_t = perguntas.normalizar

def texto_pagina(doc, p, n=80):
    return " ".join(f"w{doc[-1]}x{p}y{j}" for j in range(n))

class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.corpus = self.base / "corpus-rpg"; (self.corpus / "texto").mkdir(parents=True)
        self.ev = self.base / "evidence" / "lab-rag"; self.ev.mkdir(parents=True)
        for doc, n in (("srd-a", 200), ("srd-b", 150)):
            with open(self.corpus / "texto" / f"{doc}.jsonl", "w", encoding="utf-8") as f:
                for p in range(1, n + 1):
                    t = texto_pagina(doc, p) if p % 7 else "curta"
                    f.write(json.dumps({"doc": doc, "pagina": p, "texto": t}, ensure_ascii=False) + "\n")
    def tearDown(self):
        self.tmp.cleanup()
    def run_lab(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = lab.main(list(argv), base=self.base)
        return rc, out.getvalue(), err.getvalue()
    def sorteio(self):
        self.assertEqual(self.run_lab("sortear")[0], 0)
        with open(self.ev / "perguntas" / "sorteio.csv", encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f))
    def escrever_perguntas(self, mut=None):
        rows = self.sorteio()
        linhas = []
        for r in rows:
            txt = perguntas.pagina_texto(self.corpus, r["doc"], int(r["pagina"]))
            ws = txt.split()
            d = {"id": f"q{int(r['n']):03d}", "doc": r["doc"], "pagina": int(r["pagina"]), "lingua": r["lingua"],
                 "divisao": r["divisao"], "pergunta": "Qual e a coisa numero %s?" % r["n"], "resposta": "uma resposta curta",
                 "ancora": " ".join(ws[10:18])}
            linhas.append(d)
        if mut:
            mut(linhas)
        d = self.ev / "perguntas"
        (d / "perguntas.jsonl").write_text("".join(json.dumps(l, ensure_ascii=False) + "\n" for l in linhas), encoding="utf-8")
        return linhas

class TestSorteio(Base):
    def test_T18_AC6_150_paginas_distintas_com_divisao(self):
        """T-18: 150 distinct pages >=400 chars; en 1-100, pt 101-150; dev 33 en + 17 pt; final 67 en + 33 pt"""
        rows = self.sorteio()
        self.assertEqual(len(rows), 150)
        self.assertEqual(len({(r["doc"], r["pagina"]) for r in rows}), 150)
        for r in rows:
            self.assertNotEqual(int(r["pagina"]) % 7, 0)  # `curta` pages left out
            self.assertEqual(r["lingua"], "en" if int(r["n"]) <= 100 else "pt")
        cont = lambda l, d: sum(1 for r in rows if r["lingua"] == l and r["divisao"] == d)
        self.assertEqual((cont("en", "dev"), cont("pt", "dev"), cont("en", "final"), cont("pt", "final")), (33, 17, 67, 33))
        self.assertEqual(list(rows[0]), ["n", "doc", "pagina", "lingua", "divisao"])

    def test_T19_AC6_segunda_corrida_igual_byte_a_byte(self):
        """T-19: same text, same file byte for byte"""
        self.sorteio(); a = (self.ev / "perguntas" / "sorteio.csv").read_bytes()
        (self.ev / "perguntas" / "sorteio.csv").unlink()
        self.sorteio()
        self.assertEqual(a, (self.ev / "perguntas" / "sorteio.csv").read_bytes())

class TestConferir(Base):
    def test_T20_AC7_ok_imprime_resumo_e_sha(self):
        """T-20: prints ok 150 (dev 50, final 100; en 100, pt 50) and sha256"""
        self.escrever_perguntas()
        rc, out, _ = self.run_lab("conferir-perguntas")
        self.assertEqual(rc, 0)
        self.assertIn("ok 150 (dev 50, final 100; en 100, pt 50)", out)
        sha = hashlib.sha256((self.ev / "perguntas" / "perguntas.jsonl").read_bytes()).hexdigest()
        self.assertIn(sha, out)

    def test_T21_AC7_linha_ruim_exit2_nomeia_primeira(self):
        """T-21: `resposta` > 30 words, missing key, wrong count -> exit 2 naming the first bad line"""
        def longa(l): l[4]["resposta"] = "palavra " * 31
        self.escrever_perguntas(longa)
        rc, _, err = self.run_lab("conferir-perguntas")
        self.assertEqual(rc, 2); self.assertIn("q005", err)
        def semchave(l): del l[2]["pergunta"]
        self.escrever_perguntas(semchave)
        rc, _, err = self.run_lab("conferir-perguntas")
        self.assertEqual(rc, 2); self.assertIn("q003", err)
        def menos(l): l.pop()
        self.escrever_perguntas(menos)
        self.assertEqual(self.run_lab("conferir-perguntas")[0], 2)

    def test_T22_AC8_ouro_pela_ancora_em_ambos_os_docs(self):
        """T-22: gold = every (doc, `pagina`) holding the `ancora` after normalization"""
        d = self.corpus / "texto"
        (d / "a.jsonl").write_text(json.dumps({"doc": "a", "pagina": 1, "texto": "Intro. The Test Golem breathes blue\nfrost for six full rounds, says the Psy-\nchic book."}) + "\n", encoding="utf-8")
        (d / "b.jsonl").write_text(json.dumps({"doc": "b", "pagina": 9, "texto": "other text. the test golem breathes blue frost for six full rounds."}) + "\n", encoding="utf-8")
        paginas = perguntas.carregar_paginas(self.corpus)
        self.assertEqual(perguntas.ouro("the test golem breathes blue frost for six full rounds", paginas), [("a", 1), ("b", 9)])
        self.assertEqual(perguntas.ouro("says the psychic book", paginas), [("a", 1)])  # end-of-line hyphen joined
        self.assertEqual(perguntas.normalizar("Psy-\nchic  A\tb"), "psychic a b")

    def test_T23_AC8_ancora_fora_da_propria_pagina_ou_ouro_grande_ou_tamanho(self):
        """T-23: `ancora` not on its own page, >3 gold pages, or not 6-20 words -> exit 2 naming it"""
        def fora(l): l[1]["ancora"] = "estas palavras nao existem em pagina nenhuma aqui"
        self.escrever_perguntas(fora)
        rc, _, err = self.run_lab("conferir-perguntas"); self.assertEqual(rc, 2); self.assertIn("q002", err)
        def curta(l): l[3]["ancora"] = " ".join(l[3]["ancora"].split()[:5])
        self.escrever_perguntas(curta)
        rc, _, err = self.run_lab("conferir-perguntas"); self.assertEqual(rc, 2); self.assertIn("q004", err)
        # same passage on 4 pages -> gold > 3
        comum = "um trecho repetido em varias paginas do corpus de teste"
        paginas = {("a", i): normalizar_t(comum) + " x%d" % i for i in range(1, 5)}
        l = {"id": "q001", "doc": "a", "pagina": 1, "lingua": "pt", "divisao": "dev", "pergunta": "p", "resposta": "r", "ancora": comum}
        s = {"n": "1", "doc": "a", "pagina": "1", "lingua": "pt", "divisao": "dev"}
        with self.assertRaises(perguntas.PerguntasError) as c:
            perguntas.checar_linha(l, s, paginas)
        self.assertIn("4 páginas", str(c.exception))
        del paginas[("a", 4)]
        perguntas.checar_linha(l, s, paginas)  # 3 pages: ok

    def test_T24_AC9_pergunta_en_copiada_da_pagina(self):
        """T-24: en question sharing >=5 consecutive normalized words with its page -> exit 2"""
        pg = "The test golem breathes blue frost for six full rounds."
        self.assertEqual(perguntas.copia_consecutiva("Which golem breathes blue frost for six rounds?", pg), 6)
        self.assertLess(perguntas.copia_consecutiva("How long does the test golem's cold breath last?", pg), 5)
        def copia(l):
            ws = perguntas.pagina_texto(self.corpus, l[0]["doc"], l[0]["pagina"]).split()
            l[0]["pergunta"] = "Fale: " + " ".join(ws[20:26])
        self.escrever_perguntas(copia)
        rc, _, err = self.run_lab("conferir-perguntas"); self.assertEqual(rc, 2); self.assertIn("q001", err)
        def copia_pt(l):  # `pt` is not checked
            ws = perguntas.pagina_texto(self.corpus, l[100]["doc"], l[100]["pagina"]).split()
            l[100]["pergunta"] = "Fale: " + " ".join(ws[20:26])
        self.escrever_perguntas(copia_pt)
        self.assertEqual(self.run_lab("conferir-perguntas")[0], 0)

class TestRevisorESha(Base):
    def test_T25_AC10_amostra_revisor_20_e_fechar_com_wilson(self):
        """T-25: draws 20 of 150 deterministically; `--fechar` prints k/20 with Wilson 95%"""
        self.escrever_perguntas()
        self.assertEqual(self.run_lab("amostra-revisor")[0], 0)
        p = self.ev / "perguntas" / "amostra-revisor.csv"
        a = p.read_bytes()
        with open(p, encoding="utf-8", newline="") as f: rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 20); self.assertEqual(list(rows[0]), ["id", "pergunta", "resposta", "doc", "pagina", "veredito"])
        p.unlink(); self.run_lab("amostra-revisor"); self.assertEqual(a, p.read_bytes())
        self.assertEqual(self.run_lab("amostra-revisor", "--fechar")[0], 2)
        for i, r in enumerate(rows): r["veredito"] = "ok" if i < 17 else "nao"
        with open(p, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n"); w.writeheader(); w.writerows(rows)
        rc, out, _ = self.run_lab("amostra-revisor", "--fechar")
        self.assertEqual(rc, 0); self.assertIn("amostra revisor: 17/20 ok", out); self.assertIn("IC 95%", out)

    def test_T26_AC11_sha_do_state(self):
        """T-26: the sha256 of `perguntas.jsonl` must match the last `perguntas sha256 <hex>` line of the state file"""
        self.escrever_perguntas()
        pj = self.ev / "perguntas" / "perguntas.jsonl"
        st = self.base / "STATE.md"
        st.write_text("- x\nperguntas sha256 " + "0" * 64 + "\n", encoding="utf-8")
        with self.assertRaises(perguntas.PerguntasError):
            perguntas.exigir_sha(pj, st)
        sha = hashlib.sha256(pj.read_bytes()).hexdigest()
        st.write_text("perguntas sha256 " + "0" * 64 + "\nperguntas sha256 " + sha + "\n", encoding="utf-8")
        perguntas.exigir_sha(pj, st)  # does not raise
        st.write_text("perguntas sha256 " + sha + "\nperguntas sha256 " + "1" * 64 + "\n", encoding="utf-8")
        with self.assertRaises(perguntas.PerguntasError):
            perguntas.exigir_sha(pj, st)

class TestStats(unittest.TestCase):
    def test_T27_AC25_wilson(self):
        """T-27: Wilson 95% 70/100 -> [60.4, 78.1]; 60/100 -> [50.2, 69.1]"""
        lo, hi = stats.wilson(70, 100); self.assertEqual((round(lo * 100, 1), round(hi * 100, 1)), (60.4, 78.1))
        lo, hi = stats.wilson(60, 100); self.assertEqual((round(lo * 100, 1), round(hi * 100, 1)), (50.2, 69.1))
        self.assertEqual(stats.wilson(0, 0), (0.0, 0.0))

if __name__ == "__main__":
    unittest.main()
