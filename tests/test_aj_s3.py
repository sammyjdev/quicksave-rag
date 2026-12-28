"""Threat model tied to OWASP (S3) and the portfolio entry of the README (S4)."""
import hashlib, re, unittest
from tests.test_docs import RAIZ, _ler, _secao

T4 = """| OWASP item | what limits it here | test | what is missing |
| --- | --- | --- | --- |
| LLM06 Excessive Agency | one task only; the program sees two data files, with no network, no key and no file of the user | T-SB-12, T-SB-13, T-SB-14, T-SB-18 | no person approves the code before it runs |
| LLM10 Unbounded Consumption | 3 attempts, 2,000 output tokens, 10,000 bytes per request, worst case checked against US$ 0.80 before the first send; limits of time and memory | T-SB-16, T-SB-24, T-SB-25, T-SB-36, T-SB-38 | the ceiling counts one ledger file; another file starts from zero |
| ASI05 Unexpected Code Execution | the code runs inside `bwrap`, with 0 capabilities, no new process and nothing left at the end | T-SB-15, T-SB-17, T-SB-18, T-SB-19 | no check of the code before it runs, no filter of system calls, and the code is shown on the screen but not kept |
"""
T5 = ("Read this page again when a change touches `sandbox_codigo.py`, `modelos_agente.py`, `agente_dados.py`, "
      "`leitor_isolado.py`, `api_braco.py`, `gasto.py`, `ram.py`, `reproducao.py`, `ingest.py`, `registro.py` or the test "
      "workflow, or when the code gets a new way out to the network.")
FALTAS = ("no person approves the code before it runs", "no check of the code before it runs",
          "the code is shown on the screen but not kept", "no filter of system calls")
# line 3, the Reading line, the 8 layer rows and the last line, as they were on fdeefa0
SHA_FIXAS = "a1f3a228c6ba84d92b6d9690568b6491f79154e22b2eb019aee74d14ac5e96a4"
ID_TESTE = re.compile(r"\bT-[A-Z]{2}-\d{2}\b|\bT-\d{2}\b")


def ids_existentes():
    """Every test id that opens a test docstring in `tests/`."""
    ids = set()
    for f in (RAIZ / "tests").glob("test_*.py"):
        ids |= set(re.findall(r'"""(T-(?:[A-Z]{2}-)?\d{2}):', f.read_text(encoding="utf-8")))
    return ids


def ids_inventados(secao, existentes):
    return sorted(set(ID_TESTE.findall(secao)) - existentes)


def py_fora_do_gatilho(texto):
    """`.py` files the page names that the trigger sentence does not list."""
    gatilho = next((l for l in texto.splitlines() if l.startswith("Read this page again when")), "")
    no_gatilho = set(re.findall(r"`([\w]+\.py)`", gatilho))
    citados = set(re.findall(r"(?<![\w/])([\w]+\.py)\b", texto))
    return sorted(citados - no_gatilho)


def linhas_fixas(texto):
    ls = texto.splitlines()
    keep = [ls[2]] + [l for l in ls if l.startswith("Reading:")] + [l for l in ls if l[:4] in [f"| {i} " for i in range(1, 9)]] + [ls[-1]]
    return hashlib.sha256("\n".join(keep).encode()).hexdigest()


class TestMapaOwasp(unittest.TestCase):
    def setUp(self):
        self.tm = _ler("threat-model.md")

    def test_AJ10_secao_owasp(self):
        """T-AJ-10: "OWASP map" holds T4, between "What no barrier holds" and the Portuguese summary, with 3 rows and the 4 missing things"""
        sec = _secao(self.tm, "OWASP map")
        self.assertIsNotNone(sec)
        self.assertIn(T4, sec)
        self.assertLess(self.tm.index("## What no barrier holds"), self.tm.index("## OWASP map"))
        self.assertLess(self.tm.index("## OWASP map"), self.tm.index("Resumo em português:"))
        linhas = [l for l in sec.splitlines() if re.match(r"\| (LLM|ASI)\d\d ", l)]
        self.assertEqual([l.split()[1] for l in linhas], ["LLM06", "LLM10", "ASI05"])
        for f in FALTAS:
            self.assertIn(f, sec)

    def test_AJ11_testes_citados_existem(self):
        """T-AJ-11: every test the OWASP map names exists in tests/; 1 invented id is caught"""
        sec, existentes = _secao(self.tm, "OWASP map"), ids_existentes()
        self.assertGreaterEqual(len(set(ID_TESTE.findall(sec))), 10)
        self.assertEqual(ids_inventados(sec, existentes), [])
        self.assertEqual(ids_inventados(sec.replace("T-SB-38", "T-SB-98"), existentes), ["T-SB-98"])

    def test_AJ12_gatilho(self):
        """T-AJ-12: the page has the trigger T5, and a `.py` the page names outside the trigger list is caught"""
        self.assertIn(T5, self.tm)
        self.assertEqual(py_fora_do_gatilho(self.tm), [])
        self.assertEqual(py_fora_do_gatilho(self.tm + "\nA row about `embed.py`.\n"), ["embed.py"])

    def test_AJ_c12_linhas_que_nao_mudam(self):
        """Criterion 12: line 3, the Reading line, the 8 layer rows and the last line are the same as on fdeefa0"""
        self.assertEqual(linhas_fixas(self.tm), SHA_FIXAS)
        self.assertNotEqual(linhas_fixas(self.tm.replace("| 8 | spend | has |", "| 8 | spend | partial |")), SHA_FIXAS)


T6 = """> **In one minute.** A one-person showcase of how results get decided: a search lab over Creative Commons rules text, with 100 questions kept for the final score. The best arm had the right page among its first 5 results for 95/100 (95% interval 88.8 to 97.8, one run, 2026-12-21). Next to it, a model writes a short Python program to answer a question about data, and the program runs behind barriers that each have a test; the public test run fails if one is skipped. The limits are in [threat-model.md](threat-model.md), the decisions in [docs/decisions/](docs/decisions/). To report a problem: [SECURITY.md](SECURITY.md). To suggest a fix: [CONTRIBUTING.md](CONTRIBUTING.md)."""
VALORES_T6 = ("95/100", "88.8", "97.8", "2026-12-21")
COLETA = re.compile(r"(?i)1[.,]200 (?:sends|envios)|collection plan|plano de coleta|coleta planejada|planned collection")


def valores_fora(bloco, numbers_md):
    """Values of the block that the 95/100 row of `numbers.md` does not hold, and the row's n when it is not 100."""
    linha = next((l for l in numbers_md.splitlines() if l.startswith("| 95/100 ")), "")
    fora = [v for v in VALORES_T6 if v not in bloco or v not in linha]
    if "| n=100 |" not in linha or "100 questions" not in bloco:
        fora.append("n=100")
    return fora


class TestEntradaDePortfolio(unittest.TestCase):
    def test_AJ13_bloco_do_readme(self):
        """T-AJ-13: the README has T6 between the title and the first paragraph, with 95/100, 88.8, 97.8, n=100 and 2026-12-21 as in numbers.md"""
        r, nums = _ler("README.md"), _ler("numbers.md")
        partes = r.split("\n\n")
        self.assertTrue(partes[0].startswith("# "))
        self.assertEqual(partes[1], T6)
        self.assertTrue(partes[2].startswith("This is a short account"))
        self.assertEqual(valores_fora(T6, nums), [])
        self.assertEqual(valores_fora(T6, nums.replace("| 95/100 hit@5, Wilson 95% interval [88.8;", "| 95/100 hit@5, Wilson 95% interval [88.7;")), ["88.8"])
        self.assertEqual(valores_fora(T6.replace("97.8", "97.9"), nums), ["97.8"])

    def test_AJ_c15_sem_coleta_nem_resultado(self):
        """Criterion 15: no text of the repository mentions the planned collection of the comparison"""
        for f in sorted(RAIZ.rglob("*")):
            if not f.is_file() or {".git", ".venv", "modelos", "indices", "__pycache__"} & set(f.relative_to(RAIZ).parts):
                continue
            if f.suffix in (".md", ".py", ".yml", ".txt", ".toml", ".json") and f.name != "test_aj_s3.py":
                with self.subTest(f=str(f.relative_to(RAIZ))):
                    self.assertIsNone(COLETA.search(f.read_text(encoding="utf-8")))


if __name__ == "__main__":
    unittest.main()
