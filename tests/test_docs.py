"""Documentation checks: links, numbers, decision records, plan pages, module table and the test workflow.

Each check is a function that returns a list of problems; the tests run it on the repository and on a planted bad case."""
import re, tempfile, unittest
from datetime import date
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
PULAR = {".git", ".venv", "__pycache__", "modelos", "indices"}

LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
NUMERO = re.compile(r"[+-]?\d+(?:[.,]\d+)*(?:/\d+)?")
DATA = re.compile(r"\d{4}-\d{2}-\d{2}")
AVISO = "Written after the decision, from dated project records."
PARTES_REGISTRO = ("Context", "Options", "Decision", "Consequences", "Evidence")
PARTES_PLANO = ("Problem", "Must never", "Criteria", "Out of scope", "What changed from the plan")
FRASE_PLANO = "Summary of a private plan; this page was written during the build."
# protection words, written backwards so that this file holds none of them
PROTECAO = re.compile(r"(?i)\b(" + "|".join(w[::-1] for w in "eruces yleruces efas ylefas eetnaraug seetnaraug deetnaraug oruges aruges etnarag".split()) + r")\b")
FRASE_PROTECAO = "Nothing here claims it is " + "eruces"[::-1] + "."
TERMOS = ("RAG", "FinOps", "AIOps", "sandbox")
CAPACIDADES = ("plan", "architect", "develop", "validate", "test", "document", "organize")


def arquivos_md(raiz):
    return sorted(p for p in Path(raiz).rglob("*.md") if not PULAR & set(p.relative_to(raiz).parts))


def links_quebrados(raiz):
    """Relative links in every `.md` that point to no file or folder."""
    ruins = []
    for md in arquivos_md(raiz):
        for alvo in LINK.findall(md.read_text(encoding="utf-8")):
            if re.match(r"[a-z]+:", alvo) or alvo.startswith("#"):
                continue
            caminho = alvo.split("#", 1)[0]
            if not (md.parent / caminho).exists():
                ruins.append(f"{md.relative_to(raiz)}: {alvo}")
    return ruins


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


def _campo(texto, nome):
    m = re.search(rf"(?m)^{nome}:\s*(.+?)\s*$", texto)
    return m.group(1) if m else None


def _partes(texto):
    return {m.group(1).strip() for m in re.finditer(r"(?m)^##\s+(.+?)\s*$", texto)}


def problemas_registro(texto):
    """A decision record: 5 parts, `Decided:` and `Written:` with a date (Decided may be `not recorded`), and the notice
    on the first line when it was written after the decision or the decision date was not recorded."""
    p = [f"falta a parte {x}" for x in PARTES_REGISTRO if x not in _partes(texto)]
    decidido, escrito = _campo(texto, "Decided"), _campo(texto, "Written")
    if decidido is None or not (DATA.fullmatch(decidido) or decidido == "not recorded"):
        p.append("falta Decided")
    if escrito is None or not DATA.fullmatch(escrito):
        p.append("falta Written")
        return p
    devido = decidido == "not recorded" or (decidido is not None and DATA.fullmatch(decidido)
                                            and date.fromisoformat(escrito) > date.fromisoformat(decidido))
    if devido and texto.split("\n", 1)[0].strip() != AVISO:
        p.append("falta o aviso na 1.ª linha")
    return p


def problemas_plano(texto):
    """A plan page: up to 300 words, `Planned:` and `Written:` dates, the summary sentence and 5 parts."""
    p = [f"falta a parte {x}" for x in PARTES_PLANO if x not in _partes(texto)]
    for nome in ("Planned", "Written"):
        v = _campo(texto, nome)
        if v is None or not DATA.fullmatch(v):
            p.append(f"falta {nome}")
    if FRASE_PLANO not in texto:
        p.append("falta a frase")
    if palavras(texto) > 300:
        p.append("mais de 300 palavras")
    return p


def modulos_fora(raiz):
    """Root `.py` modules with no row in the table of `docs/architecture.md`, or with a row whose test file is missing."""
    arq = Path(raiz) / "docs" / "architecture.md"
    texto = arq.read_text(encoding="utf-8") if arq.exists() else ""
    linhas = {}
    for l in texto.splitlines():
        m = re.match(r"\|\s*`([\w]+\.py)`\s*\|", l)
        if m:
            linhas[m.group(1)] = l
    fora = []
    for f in sorted(Path(raiz).glob("*.py")):
        l = linhas.get(f.name)
        if l is None:
            fora.append(f.name)
            continue
        testes = re.findall(r"tests/(test_\w+\.py)", l)
        if not testes or not all((Path(raiz) / "tests" / t).exists() for t in testes):
            fora.append(f"{f.name} (teste)")
    return fora


def problemas_workflow(texto):
    """`.github/workflows/tests.yml`: one job on ubuntu-latest, Python 3.12, read-only, 10 minutes, PR and push to main,
    actions pinned to a 40-character sha, no secrets, and the 3 commands of the clean clone."""
    p = []
    if len(re.findall(r"(?m)^  [\w-]+:\s*$", texto.split("\njobs:", 1)[-1])) != 1:
        p.append("precisa de 1 job")
    if re.findall(r"runs-on:\s*(\S+)", texto) != ["ubuntu-latest"]:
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
    def test_VT01_links_relativos_existem(self):
        """T-VT-01: every relative link in every `.md` points to a file or folder of the repository"""
        self.assertEqual(links_quebrados(RAIZ), [])

    def test_VT02_resumos_so_com_numeros_de_numbers(self):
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

    def test_VT03_termos_explicados_no_primeiro_uso(self):
        """T-VT-03: the first use of RAG, FinOps, AIOps or sandbox in the overview is followed by its explanation in brackets"""
        ov = _ler("docs/overview.md")
        for t in TERMOS:
            i = ov.find(t)
            if i >= 0:
                self.assertTrue(ov[i + len(t):].startswith(" ("), t)

    def test_VT04_registros_de_decisao(self):
        """T-VT-04: each decision record has the 5 parts, the 2 dates and, when due, the notice; numbering is continuous from 0001"""
        regs = sorted((RAIZ / "docs" / "decisions").glob("[0-9][0-9][0-9][0-9]-*.md"))
        self.assertGreaterEqual(len(regs), 5)
        self.assertEqual([r.name[:4] for r in regs], [f"{i:04d}" for i in range(1, len(regs) + 1)])
        for r in regs:
            with self.subTest(r=r.name):
                self.assertEqual(problemas_registro(r.read_text(encoding="utf-8")), [])

    def test_VT05_paginas_de_plano(self):
        """T-VT-05: each `docs/plans/*.md` has the 2 dates, the sentence, the 5 parts and at most 300 words"""
        for r in sorted((RAIZ / "docs" / "plans").glob("*.md")):
            with self.subTest(r=r.name):
                self.assertEqual(problemas_plano(r.read_text(encoding="utf-8")), [])

    def test_VT06_tabela_de_modulos(self):
        """T-VT-06: every root `.py` has a row in the module table of `docs/architecture.md`, naming a test file that exists"""
        self.assertEqual(modulos_fora(RAIZ), [])

    def test_VT07_arquitetura(self):
        """T-VT-07: architecture has 1 mermaid diagram and a section on what it does not do, linking the threat model"""
        a = _ler("docs/architecture.md")
        self.assertEqual(a.count("```mermaid"), 1)
        sec = a.split("## What this design does not do", 1)
        self.assertEqual(len(sec), 2)
        self.assertIn("(../threat-model.md)", sec[1])

    def test_VT08_como_foi_construido(self):
        """T-VT-08: how-it-was-built has 7 rows (plan to organize), 3 columns, each row with a link, and the authorship sentence"""
        t = _ler("docs/how-it-was-built.md")
        self.assertIn("The code was written by AI agents under my direction.", t)
        for c in CAPACIDADES:
            with self.subTest(c=c):
                linhas = [l for l in t.splitlines() if re.match(rf"\|\s*{c}\s*\|", l)]
                self.assertEqual(len(linhas), 1)
                self.assertEqual(linhas[0].strip().strip("|").count("|"), 3)
                self.assertTrue(LINK.search(linhas[0]))

    def test_VT09_readme_onde_comecar(self):
        """T-VT-09: README has "Where to start" before "What was built", with 3 lines: short read, technical read, hands on"""
        r = _ler("README.md")
        self.assertLess(r.index("## Where to start"), r.index("## What was built"))
        sec = r.split("## Where to start", 1)[1].split("\n## ", 1)[0]
        itens = [l for l in sec.splitlines() if l.startswith("- ")]
        self.assertEqual(len(itens), 3)
        for alvo in ("docs/overview.md", "docs/resumo.md"):
            self.assertIn(alvo, itens[0])
        for alvo in ("docs/architecture.md", "docs/decisions/", "threat-model.md"):
            self.assertIn(alvo, itens[1])

    def test_VT10_workflow_de_testes(self):
        """T-VT-10: the test workflow follows its rules"""
        self.assertEqual(problemas_workflow(_ler(".github/workflows/tests.yml")), [])

    def test_VT11_sem_palavra_de_protecao_nem_nome_do_repo(self):
        """T-VT-11: no text file has a protection word outside the threat model sentence, nor the repository's own name"""
        nome = "quick" + "save"
        for f in sorted(RAIZ.rglob("*")):
            if not f.is_file() or PULAR & set(f.relative_to(RAIZ).parts) or f.suffix not in (".md", ".py", ".yml", ".txt", ".json", ".jsonl", ".csv"):
                continue
            t = f.read_text(encoding="utf-8").replace(FRASE_PROTECAO, "")
            with self.subTest(f=str(f.relative_to(RAIZ))):
                self.assertIsNone(PROTECAO.search(t))
                self.assertNotIn(nome, t.casefold())


REG_OK = """# 0099 Example

Decided: 2026-12-01
Written: 2026-12-01

## Context
x
## Options
x
## Decision
x
## Consequences
x
## Evidence
x
"""

PLANO_OK = """# Example

Planned: 2026-12-25
Written: 2026-12-25

Summary of a private plan; this page was written during the build.

## Problem
x
## Must never
x
## Criteria
x
## Out of scope
x
## What changed from the plan
x
"""

WF_OK = """name: tests
on:
  pull_request:
  push:
    branches: [main]
permissions:
  contents: read
jobs:
  test:
    runs-on: ubuntu-latest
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

    def test_VT12_link_quebrado(self):
        """T-VT-12: 1 broken relative link in any `.md` is caught; a good one and a web link are not"""
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "a.md").write_text("[ok](b.md) [web](https://example.invalid/x) [topo](#x)\n", encoding="utf-8")
            (Path(d) / "b.md").write_text("[ruim](sub/falta.md#y)\n", encoding="utf-8")
            self.assertEqual(links_quebrados(d), ["b.md: sub/falta.md#y"])

    def test_VT13_numero_fora(self):
        """T-VT-13: `96/100` with 95/100 in numbers.md is caught; `7,08` against 7.0847 is caught; `7.0847` in Portuguese is caught"""
        nums = "| 95/100 | 7.0847 s |"
        self.assertEqual(numeros_fora("got 96/100", nums), ["96/100"])
        self.assertEqual(numeros_fora("got 95/100 in [link](d/0001-x.md)", nums), [])
        self.assertEqual(numeros_fora("fez 7,08 s", nums, virgula=True), ["7,08"])
        self.assertEqual(numeros_fora("fez 7.0847 s", nums, virgula=True), ["7.0847"])
        self.assertEqual(numeros_fora("fez 7,0847 s", nums, virgula=True), [])

    def test_VT14_registro_sem_parte(self):
        """T-VT-14: a record without one of the 5 parts is caught"""
        self.assertEqual(problemas_registro(REG_OK), [])
        self.assertEqual(problemas_registro(REG_OK.replace("## Options\n", "")), ["falta a parte Options"])

    def test_VT15_sem_as_duas_datas(self):
        """T-VT-15: a record or a plan page without one of the 2 dates is caught"""
        self.assertIn("falta Written", problemas_registro(REG_OK.replace("Written: 2026-12-01\n", "")))
        self.assertIn("falta Decided", problemas_registro(REG_OK.replace("Decided: 2026-12-01\n", "")))
        self.assertEqual(problemas_plano(PLANO_OK), [])
        self.assertIn("falta Planned", problemas_plano(PLANO_OK.replace("Planned: 2026-12-25\n", "")))
        self.assertIn("falta Written", problemas_plano(PLANO_OK.replace("Written: 2026-12-25\n", "")))
        self.assertIn("falta a frase", problemas_plano(PLANO_OK.replace(FRASE_PLANO, "")))
        self.assertIn("mais de 300 palavras", problemas_plano(PLANO_OK + "palavra " * 300))

    def test_VT16_aviso_devido(self):
        """T-VT-16: written after the decision, or with the decision date not recorded, needs the notice on line 1"""
        tarde = REG_OK.replace("Written: 2026-12-01", "Written: 2026-12-25")
        self.assertEqual(problemas_registro(tarde), ["falta o aviso na 1.ª linha"])
        self.assertEqual(problemas_registro(AVISO + "\n" + tarde), [])
        sem = REG_OK.replace("Decided: 2026-12-01", "Decided: not recorded")
        self.assertEqual(problemas_registro(sem), ["falta o aviso na 1.ª linha"])
        self.assertEqual(problemas_registro(AVISO + "\n" + sem), [])

    def test_VT17_modulo_fora_da_tabela(self):
        """T-VT-17: a new root module without a row, or whose row names a missing test, is caught"""
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "docs").mkdir()
            (Path(d) / "tests").mkdir()
            (Path(d) / "tests" / "test_a.py").write_text("", encoding="utf-8")
            (Path(d) / "docs" / "architecture.md").write_text(
                "| `a.py` | x | tests/test_a.py |\n| `c.py` | x | tests/test_falta.py |\n", encoding="utf-8")
            for m in ("a.py", "b.py", "c.py"):
                (Path(d) / m).write_text("", encoding="utf-8")
            self.assertEqual(modulos_fora(d), ["b.py", "c.py (teste)"])

    def test_VT18_workflow_errado(self):
        """T-VT-18: an action pinned by tag (v4) instead of a sha, a self-hosted runner, a secret or a missing command is caught"""
        self.assertEqual(problemas_workflow(WF_OK), [])
        self.assertIn("ação sem sha de 40", problemas_workflow(WF_OK.replace("0123456789abcdef0123456789abcdef01234567", "v4")))
        self.assertIn("runs-on", problemas_workflow(WF_OK.replace("ubuntu-latest", "self-hosted")))
        self.assertIn("secrets", problemas_workflow(WF_OK + "      - run: echo ${{ secrets.X }}\n"))
        self.assertTrue(problemas_workflow(WF_OK.replace("      - run: .venv/bin/python -I -m unittest discover -s tests -t .\n", "")))
        self.assertIn("permissions", problemas_workflow(WF_OK.replace("contents: read", "contents: write")))


if __name__ == "__main__":
    unittest.main()
