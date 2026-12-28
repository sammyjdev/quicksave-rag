"""pypdf 7.4.2 pinned after the proof, with the published numbers left as measured (S5)."""
import hashlib, unittest
from tests.test_docs import RAIZ, _ler

# docs/isolation.md and the table rows of numbers.md, as they were on fdeefa0
SHA_ISOLAMENTO = "86848396ac76681ed3108b9e5a8dd43dc4a6210724b550083769072ec7c222ae"
SHA_TABELAS = "bece2b7229a60b7c65f7d680db75c20f82ff4dad2f6ff666ae6463ad8c7a8727"
T9_README = ("that file is as the lab pinned it, except for one line: `pypdf` went from 5.1.0 to 7.4.2 because of "
             "published advisories. The retrieval numbers were measured on text read with 5.1.0 and were not measured "
             "again; in a private comparison of 767 pages, the two versions gave different text on 682.")
T9_NUMEROS = ("The lab numbers below were measured on text read with pypdf 5.1.0. The code now pins 7.4.2, "
              "and they were not measured again.")


def linhas_de_tabela(texto):
    return "".join(l + "\n" for l in texto.split("\n") if l.startswith("|"))


class TestAjS5(unittest.TestCase):
    def test_AJ14_tabelas_e_isolamento_iguais_e_frases_t9(self):
        """T-AJ-14: the tables of numbers.md and docs/isolation.md are as on fdeefa0; README and numbers.md carry T9"""
        iso = (RAIZ / "docs" / "isolation.md").read_bytes()
        self.assertEqual(hashlib.sha256(iso).hexdigest(), SHA_ISOLAMENTO)
        num = _ler("numbers.md")
        self.assertEqual(hashlib.sha256(linhas_de_tabela(num).encode("utf-8")).hexdigest(), SHA_TABELAS)
        linhas = num.split("\n")
        self.assertEqual(linhas[4], T9_NUMEROS)
        self.assertEqual(linhas[3], "")
        self.assertEqual(linhas[5], "")
        readme = _ler("README.md")
        self.assertIn(T9_README, readme)
        self.assertNotIn("kept byte for byte as the lab pinned it", readme)

    def test_AJ14b_tabela_mudada_e_pega(self):
        """Criterion 18: a changed table row is caught"""
        num = _ler("numbers.md")
        linha = next(l for l in num.split("\n") if l.startswith("|"))
        trocada = num.replace(linha, linha + " x", 1)
        self.assertNotEqual(hashlib.sha256(linhas_de_tabela(trocada).encode("utf-8")).hexdigest(), SHA_TABELAS)

    def test_AJ_c18_os_dois_arquivos_fixam_7_4_2(self):
        """Criterion 18: both requirement files pin pypdf 7.4.2 and nothing else changed in requirements-test.txt"""
        self.assertIn("pypdf==7.4.2\n", _ler("requirements.txt"))
        self.assertNotIn("pypdf==5.1.0", _ler("requirements.txt"))
        self.assertEqual(_ler("requirements-test.txt"), "numpy==2.5.5\npypdf==7.4.2\n")


if __name__ == "__main__":
    unittest.main()
