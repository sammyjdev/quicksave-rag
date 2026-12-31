"""Documentation checks: links, numbers, decision records, plan pages, module table and the test workflow.

Each check is a function that returns a list of problems; the tests run it on the repository and on a planted bad case."""
import re, unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent

NUMERO = re.compile(r"[+-]?\d+(?:[.,]\d+)*(?:/\d+)?")
# protection words, written backwards so that this file holds none of them


def palavras(texto):
    return len(re.findall(r"[^\W_]+(?:['’-][^\W_]+)*", texto))


def numeros(texto):
    """Numbers of a text in order of first use, without link targets, code spans or file names."""
    texto = re.sub(r"\]\([^)]*\)", "]", texto)
    texto = re.sub(r"`[^`]*`", "", texto)
    vistos = []
    for n in NUMERO.findall(texto):
        if n not in vistos:
            vistos.append(n)
    return vistos


def numeros_fora(resumo, numbers_md, virgula=False):
    """Numbers of a summary that are not written the same way in `numbers.md` (in Portuguese, with a decimal comma)."""
    validos = set(NUMERO.findall(numbers_md))
    fora = []
    for n in numeros(resumo):
        if virgula and re.search(r"\d\.\d", n):
            fora.append(n)
            continue
        if (n.replace(",", ".") if virgula else n) not in validos:
            fora.append(n)
    return fora


def problemas_workflow(texto):
    """`.github/workflows/tests.yml`: one job on ubuntu-24.04, Python 3.12, read-only, 10 minutes, PR and push to main,
    actions pinned to a 40-character sha, no secrets, and the 3 commands of the clean clone."""
    p = []
    if len(re.findall(r"(?m)^  [\w-]+:\s*$", texto.split("\njobs:", 1)[-1])) != 1:
        p.append("precisa de 1 job")
    if re.findall(r"runs-on:\s*(\S+)", texto) != ["ubuntu-24.04"]:
        p.append("runs-on")
    if not re.search(r"python-version:\s*['\"]?3\.12['\"]?\s*$", texto, re.M):
        p.append("python 3.12")
    if not re.search(r"(?m)^permissions:\s*\n\s+contents:\s*read\s*$", texto):
        p.append("permissions")
    if not re.search(r"timeout-minutes:\s*10\s*$", texto, re.M):
        p.append("timeout")
    if not re.search(r"(?m)^on:\s*\n(?:\s+.*\n)*?\s+pull_request:", texto) or not re.search(r"push:\s*\n\s+branches:\s*\[\s*main\s*\]", texto):
        p.append("gatilhos")
    usos = re.findall(r"uses:\s*(\S+)", texto)
    if not usos or not all(re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", u) for u in usos):
        p.append("ação sem sha de 40")
    if "secrets." in texto:
        p.append("secrets")
    for cmd in ("python3.12 -m venv .venv", ".venv/bin/python -m pip install -r requirements-test.txt",
                ".venv/bin/python -I -m unittest discover -s tests -t ."):
        if cmd not in texto:
            p.append(f"falta: {cmd}")
    return p


def _ler(rel):
    return (RAIZ / rel).read_text(encoding="utf-8")


class TestDocsRepo(unittest.TestCase):

    def caso_VT02_resumos_so_com_numeros_de_numbers(self):
        """T-VT-02: overview and resumo up to 400 words, 3 to 5 numbers, all in `numbers.md`, same list and order, decimal comma in Portuguese"""
        nums = _ler("numbers.md")
        ov, rs = _ler("docs/overview.md"), _ler("docs/resumo.md")
        self.assertLessEqual(palavras(ov), 400)
        self.assertLessEqual(palavras(rs), 400)
        self.assertNotIn("```", ov)
        self.assertEqual(numeros_fora(ov, nums), [])
        self.assertEqual(numeros_fora(rs, nums, virgula=True), [])
        self.assertTrue(3 <= len(numeros(ov)) <= 5, numeros(ov))
        self.assertEqual([n.replace(",", ".") for n in numeros(rs)], numeros(ov))


    def caso_VT10_workflow_de_testes(self):
        """T-VT-10: the test workflow follows its rules"""
        self.assertEqual(problemas_workflow(_ler(".github/workflows/tests.yml")), [])


WF_OK = """name: tests
on:
  pull_request:
  push:
    branches: [main]
permissions:
  contents: read
jobs:
  test:
    runs-on: ubuntu-24.04
    timeout-minutes: 10
    steps:
      - uses: actions/checkout@0123456789abcdef0123456789abcdef01234567
      - uses: actions/setup-python@0123456789abcdef0123456789abcdef01234567
        with:
          python-version: "3.12"
      - run: python3.12 -m venv .venv
      - run: .venv/bin/python -m pip install -r requirements-test.txt
      - run: .venv/bin/python -I -m unittest discover -s tests -t .
"""


class TestCasosPlantados(unittest.TestCase):
    """One planted bad case per check: each check must catch it."""


    def caso_VT13_numero_fora(self):
        """T-VT-13: `96/100` with 95/100 in numbers.md is caught; `7,08` against 7.0847 is caught; `7.0847` in Portuguese is caught"""
        nums = "| 95/100 | 7.0847 s |"
        self.assertEqual(numeros_fora("got 96/100", nums), ["96/100"])
        self.assertEqual(numeros_fora("got 95/100 in [link](d/0001-x.md)", nums), [])
        self.assertEqual(numeros_fora("fez 7,08 s", nums, virgula=True), ["7,08"])
        self.assertEqual(numeros_fora("fez 7.0847 s", nums, virgula=True), ["7.0847"])
        self.assertEqual(numeros_fora("fez 7,0847 s", nums, virgula=True), [])


    def caso_VT18_workflow_errado(self):
        """T-VT-18: an action pinned by tag (v4) instead of a sha, a self-hosted runner, a secret or a missing command is caught"""
        self.assertEqual(problemas_workflow(WF_OK), [])
        self.assertIn("ação sem sha de 40", problemas_workflow(WF_OK.replace("0123456789abcdef0123456789abcdef01234567", "v4")))
        self.assertIn("runs-on", problemas_workflow(WF_OK.replace("ubuntu-24.04", "self-hosted")))
        self.assertIn("secrets", problemas_workflow(WF_OK + "      - run: echo ${{ secrets.X }}\n"))
        self.assertTrue(problemas_workflow(WF_OK.replace("      - run: .venv/bin/python -I -m unittest discover -s tests -t .\n", "")))
        self.assertIn("permissions", problemas_workflow(WF_OK.replace("contents: read", "contents: write")))


# Later parts of the showcase: spend, operations and isolation pages, buy-vs-build records and plan pages.


def bloco_depois(texto, marca, lingua):
    """The fenced block of `lingua` that follows the first `marca`."""
    i = texto.find(marca)
    if i < 0:
        return None
    m = re.compile(rf"```{lingua}\n(.*?)```", re.S).search(texto, i)
    return m.group(1) if m else None


class TestDocsEtapas(unittest.TestCase):
    def caso_VT19_readme_mostra_o_comando_de_gasto(self):
        """T-VT-19: README shows `relatorio-gasto` on the example ledger with its byte-exact output, no longer says no command is a first step, and its 3rd "Where to start" line is the command"""
        import subprocess, sys
        r = _ler("README.md")
        self.assertNotIn("None of them is a first step", r)
        sec = r.split("## Where to start", 1)[1].split("\n## ", 1)[0]
        self.assertIn("relatorio-gasto", [l for l in sec.splitlines() if l.startswith("- ")][2])
        cmd = bloco_depois(r, "## Spend report", "sh")
        self.assertIsNotNone(cmd)
        argv = cmd.strip().split()
        self.assertEqual(argv[:4], [".venv/bin/python", "-I", "lab.py", "relatorio-gasto"])
        self.assertIn("exemplos/gasto-ficticio.jsonl", argv)
        saida = subprocess.run([sys.executable, "-I", "lab.py"] + argv[3:], cwd=RAIZ, capture_output=True, timeout=60,
                               env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"})
        self.assertEqual(saida.returncode, 0, saida.stderr)
        self.assertEqual(bloco_depois(r, cmd, "text"), saida.stdout.decode("utf-8"))


class TestDocsOperacao(unittest.TestCase):
    def caso_VT28_readme_mostra_o_comando_de_operacao(self):
        """T-VT-28: README shows `relatorio-operacao` on the example series with its byte-exact output, and its 3rd "Where to start" line names it"""
        import subprocess, sys
        r = _ler("README.md")
        sec = r.split("## Where to start", 1)[1].split("\n## ", 1)[0]
        self.assertIn("relatorio-operacao", [l for l in sec.splitlines() if l.startswith("- ")][2])
        cmd = bloco_depois(r, "## Daily readings", "sh")
        self.assertIsNotNone(cmd)
        argv = cmd.strip().split()
        self.assertEqual(argv[:4], [".venv/bin/python", "-I", "lab.py", "relatorio-operacao"])
        self.assertIn("exemplos/operacao-ficticia.csv", argv)
        saida = subprocess.run([sys.executable, "-I", "lab.py"] + argv[3:], cwd=RAIZ, capture_output=True, timeout=60,
                               env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"})
        self.assertEqual(saida.returncode, 0, saida.stderr)
        self.assertEqual(bloco_depois(r, cmd, "text"), saida.stdout.decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
