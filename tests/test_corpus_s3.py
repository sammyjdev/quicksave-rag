import json, unittest
from tests.test_s1_ingestao import Base, FRASE
from tests.pdfmake import make_pdf
import ingest

TEXTO = "Section about local indexes with enough words to count as a page."
DOC = ["Title page with no phrase", "Legal\n" + FRASE + " and more words here.", TEXTO, "", TEXTO + " again"]


class TestIngestaoLocal(Base):
    def poe_local(self, nome, pags, pag=2):
        b = make_pdf(pags)
        import hashlib
        (self.corpus / f"{nome}.pdf").write_bytes(b)
        sha = hashlib.sha256(b).hexdigest()
        with open(self.corpus / "ATRIBUICAO.md", "a", encoding="utf-8") as f:
            f.write(f"| {nome} | {sha} | https://x.invalid/{nome}.pdf | 2026-12-23 | CC-BY-4.0 | {FRASE} | {pag} | local |\n")

    def test_C12_AC12_13_doc_local_com_frase_na_pagina_2_e_lido_sem_tocar_o_srd(self):
        """C12: WHEN doc is `local` and its phrase sits on page 2 THEN `ingerir` exits 0, writes 1 line per page and leaves the SRD text identical"""
        self.poe("srd-5.1")
        self.assertEqual(self.run_lab("ingerir")[0], 0)
        srd = (self.corpus / "texto" / "srd-5.1.jsonl").read_bytes()
        self.poe_local("doc-local", DOC)
        rc, _, err = self.run_lab("ingerir")
        self.assertEqual(rc, 0, err)
        linhas = (self.corpus / "texto" / "doc-local.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(linhas), len(DOC))
        self.assertEqual((self.corpus / "texto" / "srd-5.1.jsonl").read_bytes(), srd)

    def test_C13_AC13_pagina_sem_texto_listada_no_s1_ingestao(self):
        """C13: WHEN a page has no text THEN `s1-ingestao.md` lists it as `sem texto`"""
        self.poe_local("doc-local", DOC)
        self.assertEqual(self.run_lab("ingerir")[0], 0)
        t = (self.ev / "s1-ingestao.md").read_text(encoding="utf-8")
        self.assertIn("sem texto", t)

    def test_C14_AC12_doc_local_sai_como_local(self):
        """C14: the permission of a doc written with `| local |` is `saida=local`"""
        self.poe_local("doc-local", DOC)
        lic, saida = ingest.permissoes(self.corpus / "ATRIBUICAO.md")
        self.assertEqual(saida["doc-local"], "local")


if __name__ == "__main__":
    unittest.main()
