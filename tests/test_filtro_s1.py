"""Filter: the `pagina` index only keeps pages that pass `ingest.tem_texto`."""
import hashlib, io, contextlib, json, tempfile, unittest
from pathlib import Path
from unittest import mock
import lab, busca, ingest
from tests.test_s4_vetor import FakeEmb
import embed


def pag(ts):
    return [("d", i + 1, t) for i, t in enumerate(ts)]


class TestFiltroPagina(unittest.TestCase):
    def test_TF01_AC1_pagina_so_com_texto_vira_chunk_na_ordem_de_entrada(self):
        """T-F01: WHEN `chunks(pagina)` THEN one chunk per page with `tem_texto`, in input order, none for the others"""
        vinte = "x" * 20
        cs = busca.chunks(pag(["", " \n\t ", "y" * 19, vinte, "z" * 25]), "pagina")
        self.assertEqual([(c["doc"], c["paginas"], c["texto"]) for c in cs], [("d", [4], vinte), ("d", [5], "z" * 25)])

    def test_TF01_AC1_borda_20_e_as_paginas_de_T28_seguem_com_2_chunks(self):
        """T-F01: exactly 20 -> 1 chunk; 19 -> 0; the pages of T-28 (20 and 28 characters) -> 2"""
        self.assertEqual(len(busca.chunks(pag(["a" * 20]), "pagina")), 1)
        self.assertEqual(len(busca.chunks(pag(["a" * 19]), "pagina")), 0)
        p = [("d", 1, " ".join(f"p1w{j}" for j in range(5))), ("d", 2, " ".join(f"p2w{j}" for j in range(7)))]
        self.assertEqual(len(busca.chunks(p, "pagina")), 2)

    def test_TF01_AC1_chama_ingest_tem_texto_e_nao_copia_a_regra(self):
        """T-F01: the rule is `ingest.tem_texto` itself (called, not copied)"""
        with mock.patch.object(ingest, "tem_texto", side_effect=lambda t: t == "sim") as m:
            cs = busca.chunks(pag(["sim", "nao", "sim"]), "pagina")
        self.assertEqual([c["paginas"] for c in cs], [[1], [3]])
        self.assertEqual(m.call_count, 3)

    def test_TF02_AC2_segue_ingest_MIN_TEXTO(self):
        """T-F02: WHEN `ingest.MIN_TEXTO` is patched THEN the filter follows it ('curta' = 5 characters)"""
        with mock.patch.object(ingest, "MIN_TEXTO", 6):
            self.assertEqual(len(busca.chunks(pag(["curta"]), "pagina")), 0)
        with mock.patch.object(ingest, "MIN_TEXTO", 5):
            self.assertEqual(len(busca.chunks(pag(["curta"]), "pagina")), 1)

    def test_TF03_AC3_fixo_e_secao_nao_mudam_com_pagina_curta(self):
        """T-F03: fixo and secao still keep the word 'curta' of a short page"""
        ps = [("d", 1, " ".join(f"a{j}" for j in range(200))), ("d", 2, "curta"), ("d", 3, " ".join(f"b{j}" for j in range(200)))]
        for modo in ("fixo", "secao"):
            cs = busca.chunks(ps, modo)
            self.assertTrue(any("curta" in c["texto"].split() for c in cs), modo)


class TestIndexarFiltrado(unittest.TestCase):
    def test_TF04_AC4_indexar_vetor_grava_so_as_paginas_com_texto_e_nao_mexe_no_texto(self):
        """T-F04: 10 pages (2 empty, 1 of 19 characters) -> `pagina.json` 7 chunks, `vetor-pagina.npy` 7 rows, `texto/*.jsonl` same sha256"""
        import numpy as np
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            (base / "corpus-rpg" / "texto").mkdir(parents=True)
            textos = {1: "", 2: "", 3: "m" * 19}
            f = base / "corpus-rpg" / "texto" / "d.jsonl"
            with open(f, "w", encoding="utf-8") as fh:
                for p in range(1, 11):
                    fh.write(json.dumps({"doc": "d", "pagina": p, "texto": textos.get(p, f"pagina {p} com texto bastante")}) + "\n")
            antes = hashlib.sha256(f.read_bytes()).hexdigest()
            embed.FACTORY = lambda m: FakeEmb()
            self.addCleanup(lambda: setattr(embed, "FACTORY", None))
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = lab.main(["indexar", "--chunk", "pagina", "--busca", "vetor"], base=base)
            self.assertEqual(rc, 0, err.getvalue())
            idx = list((base / "tools" / "lab-rag" / "indices").glob("pagina.json"))
            self.assertEqual(len(idx), 1)
            cs = busca.ler_indice(idx[0])
            self.assertEqual([c["paginas"] for c in cs], [[p] for p in range(4, 11)])
            self.assertEqual(np.load(idx[0].parent / "vetor-pagina.npy").shape[0], 7)
            self.assertEqual(hashlib.sha256(f.read_bytes()).hexdigest(), antes)
