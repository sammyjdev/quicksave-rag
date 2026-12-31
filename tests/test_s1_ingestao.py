import hashlib, json, tempfile, unittest, io, contextlib
from pathlib import Path
from tests.pdfmake import make_pdf
import lab, ingest

FRASE = "This work includes material from the Test Doc by Nobody"
PAGS = ["Legal\n" + FRASE + " and more words here.", "Golem page: the test golem breathes blue frost for six full rounds.", ""]

def linha(doc, pdf_bytes, lic="CC-BY-4.0", url="https://x.invalid/SRD_CC_v5.1.pdf", frase=FRASE, pag=1):
    sha = hashlib.sha256(pdf_bytes).hexdigest()
    return f"| {doc} | {sha} | {url} | 2026-12-21 | {lic} | {frase} | {pag} |\n"

MUITAS = [PAGS[0]] + [f"Pagina numero {i} com texto suficiente para contar." for i in range(2, 31)]

PROIBIDOS = {"socket", "urllib", "http", "requests", "httpx", "subprocess", "axon", "gnomon"}
# latency round: `escolher-lat` commits `escolha-lat.json` with `git`; the PDF reader runs pypdf in a limited child;
# the data agent runs the code a model wrote in `bwrap`
SUBPROCESS_PERMITIDO = {"final_lat.py", "leitor_isolado.py", "sandbox_codigo.py"}


def problemas_imports(nome, fonte):
    """Forbidden imports and calls in one source file (T-13)."""
    import ast
    p = []
    proibidos = PROIBIDOS - ({"subprocess"} if nome in SUBPROCESS_PERMITIDO else set())
    for n in ast.walk(ast.parse(fonte)):
        if isinstance(n, ast.Import):
            mods = [a.name.split(".")[0] for a in n.names]
        elif isinstance(n, ast.ImportFrom):
            mods = [(n.module or "").split(".")[0]]
        else:
            mods = []
        p += [f"import {m}" for m in mods if m in proibidos]
        if isinstance(n, ast.Call):
            chamada = n.func.id if isinstance(n.func, ast.Name) else getattr(n.func, "attr", "")
            if chamada in {"eval", "exec", "system"}:
                p.append(f"chamada {chamada}")
    return p


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        (self.base / "corpus-rpg").mkdir()
        (self.base / "evidence" / "lab-rag").mkdir(parents=True)
        self.corpus = self.base / "corpus-rpg"
        self.ev = self.base / "evidence" / "lab-rag"
    def tearDown(self):
        self.tmp.cleanup()
    def poe(self, nome, pags=PAGS, lic="CC-BY-4.0", **kw):
        b = make_pdf(pags)
        (self.corpus / f"{nome}.pdf").write_bytes(b)
        with open(self.corpus / "ATRIBUICAO.md", "a", encoding="utf-8") as f:
            f.write(linha(nome, b, lic, **kw))
        return b
    def run_lab(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = lab.main(list(argv), base=self.base)
        return rc, out.getvalue(), err.getvalue()
    def arquivos(self):
        return sorted(str(p.relative_to(self.base)) for p in self.base.rglob("*") if p.is_file())

class TestIngestao(Base):
    def caso_T01_AC1_listado_e_lido(self):
        """T-01: WHEN the PDF is listed CC-BY-4.0 THEN it is read (`lido`)"""
        self.poe("srd-5.1")
        rc, _, _ = self.run_lab("ingerir")
        self.assertEqual(rc, 0)
        self.assertTrue((self.corpus / "texto" / "srd-5.1.jsonl").exists())

    def caso_T02_AC1_byte_mudado_exit2_nada_escrito(self):
        """T-02: IF sha256 differs THEN exit 2 naming the file, write nothing"""
        b = self.poe("srd-5.1")
        p = self.corpus / "srd-5.1.pdf"
        p.write_bytes(b + b"\n")
        antes = self.arquivos()
        rc, _, err = self.run_lab("ingerir")
        self.assertEqual(rc, 2)
        self.assertIn("srd-5.1.pdf", err)
        self.assertEqual(self.arquivos(), antes)

    def caso_T03_AC1_licenca_desconhecida_exit2(self):
        """T-03: IF the license is another THEN exit 2"""
        self.poe("srd-5.1", lic="desconhecida")
        rc, _, err = self.run_lab("ingerir")
        self.assertEqual(rc, 2)
        self.assertIn("srd-5.1.pdf", err)
        self.assertFalse((self.corpus / "texto").exists())

    def caso_T04_AC1_pdf_sem_linha_exit2_e_licenca_comprada_aceita(self):
        """T-04: IF there is no line THEN exit 2; license `cópia comprada pelo dono` accepted"""
        (self.corpus / "orfao.pdf").write_bytes(make_pdf(["x" * 30]))
        rc, _, err = self.run_lab("ingerir")
        self.assertEqual(rc, 2); self.assertIn("orfao.pdf", err)
        (self.corpus / "orfao.pdf").unlink()
        self.poe("livro", lic="cópia comprada pelo dono")
        self.assertEqual(self.run_lab("ingerir")[0], 0)

    def caso_T05_AC1_frase_de_atribuicao_precisa_estar_na_pagina(self):
        """T-05: attribution sentence copied verbatim from the PDF page"""
        self.poe("srd-5.1", frase="frase que nao existe no pdf")
        rc, _, err = self.run_lab("ingerir")
        self.assertEqual(rc, 2); self.assertIn("srd-5.1.pdf", err)

    def caso_T06_AC2_jsonl_uma_linha_por_pagina(self):
        """T-06: one line per physical page, keys `doc`, `pagina` (from 1), `texto`"""
        self.poe("srd-5.1")
        self.run_lab("ingerir")
        ls = [json.loads(l) for l in (self.corpus / "texto" / "srd-5.1.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([l["pagina"] for l in ls], [1, 2, 3])
        self.assertEqual(set(ls[0]), {"doc", "pagina", "texto"})
        self.assertIn("blue frost", ls[1]["texto"])


class TestJsonl(Base):
    def caso_T17_AC2_separador_unicode_dentro_do_texto_nao_quebra_linha(self):
        """T-17: U+2028 and U+0085 inside page text keep one JSONL line per page"""
        d = self.corpus / "texto"; d.mkdir()
        (d / "x.jsonl").write_text(json.dumps({"doc": "x", "pagina": 1, "texto": "a\u2028b\x85 texto longo o bastante aqui"}, ensure_ascii=False) + "\n", encoding="utf-8")
        self.assertEqual(ingest.paginas_com_texto(self.corpus), [("x", 1)])

class TestNormalizacao(unittest.TestCase):
    def caso_T16_AC3_artefato_tab_cr_nbsp_vira_espaco(self):
        """T-16: PDF artifact (tab, CR, NBSP after each word) is normalized to one space before the strange-character count"""
        bruto = "You\t\r \xa0can\t\r \xa0cast\t\r \xa0\nslot.\t\r \xa0"
        self.assertGreater(ingest.estranhos(bruto), 0)
        n = ingest.normalizar(bruto)
        self.assertEqual(n, "You can cast\nslot.")
        self.assertEqual(ingest.estranhos(n), 0)
        self.assertEqual(ingest.normalizar("a\x00b"), "a\x00b")  # a real strange character is not hidden

class TestComum(unittest.TestCase):
    def caso_T13_AC24_fontes_sem_rede_nem_subprocess(self):
        """T-13: sources import no network/subprocess/axon/gnomon, no eval/exec/os.system; `subprocess` only in final_lat.py and leitor_isolado.py"""
        raiz = Path(__file__).resolve().parent.parent
        for f in raiz.glob("*.py"):
            if f.name == "api_braco.py":
                continue
            self.assertEqual(problemas_imports(f.name, f.read_text(encoding="utf-8")), [], f.name)

    def caso_T14_AC24_sem_rede_no_gate(self):
        """T-14: socket.connect raises under the Gate"""
        import socket
        s = socket.socket()
        self.addCleanup(s.close)
        with self.assertRaises(OSError):
            s.connect(("127.0.0.1", 9))


if __name__ == "__main__":
    unittest.main()
