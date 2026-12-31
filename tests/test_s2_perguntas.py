import csv, hashlib, json, tempfile, unittest, io, contextlib
from pathlib import Path
import lab, perguntas, stats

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


class TestConferir(Base):
    def caso_T20_AC7_ok_imprime_resumo_e_sha(self):
        """T-20: prints ok 150 (dev 50, final 100; en 100, pt 50) and sha256"""
        self.escrever_perguntas()
        rc, out, _ = self.run_lab("conferir-perguntas")
        self.assertEqual(rc, 0)
        self.assertIn("ok 150 (dev 50, final 100; en 100, pt 50)", out)
        sha = hashlib.sha256((self.ev / "perguntas" / "perguntas.jsonl").read_bytes()).hexdigest()
        self.assertIn(sha, out)


class TestRevisorESha(Base):

    def caso_T26_AC11_sha_do_state(self):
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
    def caso_T27_AC25_wilson(self):
        """T-27: Wilson 95% 70/100 -> [60.4, 78.1]; 60/100 -> [50.2, 69.1]"""
        lo, hi = stats.wilson(70, 100); self.assertEqual((round(lo * 100, 1), round(hi * 100, 1)), (60.4, 78.1))
        lo, hi = stats.wilson(60, 100); self.assertEqual((round(lo * 100, 1), round(hi * 100, 1)), (50.2, 69.1))
        self.assertEqual(stats.wilson(0, 0), (0.0, 0.0))

if __name__ == "__main__":
    unittest.main()
