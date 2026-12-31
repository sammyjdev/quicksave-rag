"""The numbers the README shows first are the ones `numbers.md` publishes. Point 5 (numbers) of the test rule."""
import unittest
from tests.test_docs import _ler

T6 = """> **In one minute.** A one-person showcase of how results get decided: a search lab over Creative Commons rules text, with 100 questions kept for the final score. The best arm had the right page among its first 5 results for 95/100 (95% interval 88.8 to 97.8, one run, 2026-12-21). Next to it, a model writes a short Python program to answer a question about data, and the program runs behind barriers that each have a test; the public test run fails if one is skipped. The limits are in [threat-model.md](threat-model.md), the decisions in [docs/decisions/](docs/decisions/). To report a problem: [SECURITY.md](SECURITY.md). To suggest a fix: [CONTRIBUTING.md](CONTRIBUTING.md)."""
VALORES_T6 = ("95/100", "88.8", "97.8", "2026-12-21")


def valores_fora(bloco, numbers_md):
    """Values of the block that the 95/100 row of `numbers.md` does not hold, and the row's n when it is not 100."""
    linha = next((l for l in numbers_md.splitlines() if l.startswith("| 95/100 ")), "")
    fora = [v for v in VALORES_T6 if v not in bloco or v not in linha]
    if "| n=100 |" not in linha or "100 questions" not in bloco:
        fora.append("n=100")
    return fora


class TestNumerosDoReadme(unittest.TestCase):
    def caso_numeros_do_readme_batem_com_numbers_md(self):
        """Given the one-minute block of the README and `numbers.md`, when they are compared, then 95/100, 88.8, 97.8,
        n=100 and 2026-12-21 are the same in both; a value changed on either side is caught"""
        r, nums = _ler("README.md"), _ler("numbers.md")
        partes = r.split("\n\n")
        self.assertTrue(partes[0].startswith("# "))
        self.assertEqual(partes[1], T6)
        self.assertEqual(valores_fora(partes[1], nums), [])
        self.assertEqual(valores_fora(T6, nums.replace("| 95/100 hit@5, Wilson 95% interval [88.8;", "| 95/100 hit@5, Wilson 95% interval [88.7;")), ["88.8"])
        self.assertEqual(valores_fora(T6.replace("97.8", "97.9"), nums), ["97.8"])


if __name__ == "__main__":
    unittest.main()
