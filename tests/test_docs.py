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


# Later parts of the showcase: spend, operations and isolation pages, buy-vs-build records and plan pages.
COLUNAS_RESULTADO = ("number", "what", "period", "source", "type")
TIPOS_RESULTADO = ("measured", "fictitious")
PARTES_COMPRA = ("Need", "Buy", "Build", "Decision", "When I would buy", "Evidence")
LACUNA_PRECO = "hosted price not read"
CICLO_FINOPS = ("Before the call", "During the call", "After the call")


def _celulas(linha):
    return [c.strip() for c in linha.strip().strip("|").split("|")]


def problemas_tabelas(texto):
    """Result tables: at least 1, with exactly the 5 columns, and `type` only `measured` or `fictitious` on every row."""
    p, achou, cab = [], False, None
    for l in texto.splitlines():
        if not l.lstrip().startswith("|"):
            cab = None
            continue
        c = _celulas(l)
        if cab is None:
            cab = c
            if "number" in [x.lower() for x in c]:
                achou = True
                if tuple(x.lower() for x in c) != COLUNAS_RESULTADO:
                    p.append(f"colunas: {c}")
            continue
        if set("".join(c)) <= set("-: ") or "number" not in [x.lower() for x in cab]:
            continue
        if len(c) != len(COLUNAS_RESULTADO) or c[-1] not in TIPOS_RESULTADO:
            p.append(f"type: {l.strip()}")
    if not achou:
        p.append("sem tabela de resultados")
    return p


def _secao(texto, nome):
    m = re.search(rf"(?ms)^##\s+{re.escape(nome)}\s*$(.*?)(?=^##\s|\Z)", texto)
    return m.group(1) if m else None


def problemas_compra(texto):
    """A buy-vs-build record: the 5 record parts, the 6 buy-vs-build parts, and each price with a date and an https address."""
    p = problemas_registro(texto)
    p += [f"falta a parte {x}" for x in PARTES_COMPRA if x not in _partes(texto)]
    for l in texto.splitlines():
        if re.search(r"US\$\s*\d", l) and LACUNA_PRECO not in l and not (DATA.search(l) and "https://" in l):
            p.append(f"preço sem data ou endereço: {l.strip()}")
    return p


def problemas_criterios_plano(texto):
    """The criteria of a plan page: 3 to 6 items, each naming the test that checks it."""
    sec = _secao(texto, "Criteria") or ""
    itens = [l for l in sec.splitlines() if re.match(r"\s*(?:[-*]|\d+\.)\s", l)]
    p = [] if 3 <= len(itens) <= 6 else [f"{len(itens)} critérios"]
    p += [f"sem teste: {l.strip()}" for l in itens if not re.search(r"T-[A-Z]{2}-\d\d|test_\w+", l)]
    return p


def problemas_finops(texto):
    """The spend page: the 3 parts of the cycle, each linking code and a test, a part on what it does not do,
    the 2 measured totals, and the 2 sentences on where the numbers come from."""
    p = []
    for nome in CICLO_FINOPS:
        sec = _secao(texto, nome)
        if sec is None:
            p.append(f"falta a parte {nome}")
            continue
        alvos = LINK.findall(sec)
        if not any(re.search(r"(^|/)\w+\.py(#.*)?$", a) and "tests/" not in a for a in alvos):
            p.append(f"{nome}: sem link para o código")
        if not any(re.search(r"tests/test_\w+\.py", a) for a in alvos):
            p.append(f"{nome}: sem link para o teste")
    if _secao(texto, "What it does not do") is None:
        p.append("falta a parte What it does not do")
    for n in ("0.3652", "0.4159"):
        if not re.search(rf"(?m)^\|\s*US\$ {re.escape(n)}\s*\|.*\|\s*measured\s*\|\s*$", texto):
            p.append(f"falta a linha {n}")
    for frase in ("from the lab's own ledger", "the provider's bill was not checked against the ledger"):
        if frase not in texto:
            p.append(f"falta: {frase}")
    return p


def bloco_depois(texto, marca, lingua):
    """The fenced block of `lingua` that follows the first `marca`."""
    i = texto.find(marca)
    if i < 0:
        return None
    m = re.compile(rf"```{lingua}\n(.*?)```", re.S).search(texto, i)
    return m.group(1) if m else None


class TestDocsEtapas(unittest.TestCase):
    def test_VT19_readme_mostra_o_comando_de_gasto(self):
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

    def test_VT20_pagina_de_gasto(self):
        """T-VT-20: `docs/finops.md` follows its rules"""
        t = _ler("docs/finops.md")
        self.assertEqual(problemas_finops(t), [])

    def test_VT21_tabelas_de_resultado(self):
        """T-VT-21: every result page that exists has result tables with the 5 columns and a valid type"""
        for nome in ("finops.md", "aiops.md", "isolation.md"):
            arq = RAIZ / "docs" / nome
            if arq.exists():
                with self.subTest(nome=nome):
                    self.assertEqual(problemas_tabelas(arq.read_text(encoding="utf-8")), [])

    def test_VT22_registros_de_compra(self):
        """T-VT-22: records 0006 on are buy-vs-build records with all parts and dated prices"""
        regs = sorted((RAIZ / "docs" / "decisions").glob("[0-9][0-9][0-9][0-9]-*.md"))
        compra = [r for r in regs if int(r.name[:4]) >= 6]
        self.assertGreaterEqual(len(compra), 1)
        for r in compra:
            with self.subTest(r=r.name):
                self.assertEqual(problemas_compra(r.read_text(encoding="utf-8")), [])

    def test_VT23_paginas_de_plano_das_etapas(self):
        """T-VT-23: the spend step has a plan page, and every plan page has 3 to 6 criteria, each naming its test"""
        self.assertTrue((RAIZ / "docs" / "plans" / "finops.md").exists())
        for r in sorted((RAIZ / "docs" / "plans").glob("*.md")):
            with self.subTest(r=r.name):
                self.assertEqual(problemas_criterios_plano(r.read_text(encoding="utf-8")), [])


COMPRA_OK = """Written after the decision, from dated project records.

# 0006 x

Decided: 2026-01-30
Written: 2026-01-31

## Context
x
## Need
x
## Options
x
## Buy
| plan | price | read |
| --- | --- | --- |
| Free | US$ 0 a month | 2026-01-31, https://example.invalid/pricing |
## Build
x
## Decision
x
## When I would buy
x
## Consequences
x
## Evidence
x
"""

TABELA_OK = """| number | what | period | source | type |
| --- | --- | --- | --- | --- |
| US$ 1.0000 | x | 2026-01-31 | x | measured |
"""


class TestCasosPlantadosEtapas(unittest.TestCase):
    def test_VT24_tabela_sem_type(self):
        """T-VT-24: a result row with an empty or unknown `type`, or a table without the 5 columns, is caught"""
        self.assertEqual(problemas_tabelas(TABELA_OK), [])
        self.assertTrue(problemas_tabelas(TABELA_OK.replace("| measured |", "|  |")))
        self.assertTrue(problemas_tabelas(TABELA_OK.replace("| measured |", "| estimated |")))
        self.assertTrue(problemas_tabelas(TABELA_OK.replace("| source |", "|")))
        self.assertIn("sem tabela de resultados", problemas_tabelas("texto"))

    def test_VT25_compra_sem_parte_ou_preco_sem_data(self):
        """T-VT-25: a buy-vs-build record without a part, or with a price without a date, is caught; a written gap is accepted"""
        self.assertEqual(problemas_compra(COMPRA_OK), [])
        self.assertIn("falta a parte When I would buy", problemas_compra(COMPRA_OK.replace("## When I would buy", "## Later")))
        self.assertTrue(problemas_compra(COMPRA_OK.replace("2026-01-31, https", "https")))
        self.assertEqual(problemas_compra(COMPRA_OK + "Pro: US$ 9, hosted price not read\n"), [])

    def test_VT26_criterios_do_plano(self):
        """T-VT-26: a plan page with 2 criteria, or a criterion without a test, is caught"""
        ok = "## Criteria\n- a (T-FO-01)\n- b (test_x)\n- c (T-FO-02)\n## Out of scope\n"
        self.assertEqual(problemas_criterios_plano(ok), [])
        self.assertTrue(problemas_criterios_plano(ok.replace("- c (T-FO-02)\n", "")))
        self.assertTrue(problemas_criterios_plano(ok.replace("(test_x)", "(none)")))

    def test_VT27_pagina_de_gasto_errada(self):
        """T-VT-27: the spend page without a cycle part, a test link or a sentence is caught"""
        ok = ("## Before the call\n[a](../gasto.py) [t](../tests/test_r2_s1.py)\n"
              "## During the call\n[a](../gasto.py) [t](../tests/test_r2_s1.py)\n"
              "## After the call\n[a](../gasto.py) [t](../tests/test_r2_s1.py)\n"
              "## What it does not do\nx\n"
              "| US$ 0.3652 | a | b | c | measured |\n| US$ 0.4159 | a | b | c | measured |\n"
              "from the lab's own ledger; the provider's bill was not checked against the ledger\n")
        self.assertEqual(problemas_finops(ok), [])
        self.assertIn("During the call: sem link para o teste",
                      problemas_finops(ok.replace("## During the call\n[a](../gasto.py) [t](../tests/test_r2_s1.py)", "## During the call\n[a](../gasto.py)")))
        self.assertIn("falta a parte After the call", problemas_finops(ok.replace("## After the call", "## Later")))
        self.assertIn("falta a linha 0.4159", problemas_finops(ok.replace("| US$ 0.4159", "| US$ 0.4160")))
        self.assertTrue(problemas_finops(ok.replace("from the lab's own ledger", "")))


CASO_AIOPS = ("Signal:", "Hypothesis:", "Not measured:", "Decision by a person:")
HORA = re.compile(r"\b\d{1,2}:\d{2}\b")


def problemas_aiops(texto):
    """The daily-readings page: fixed rules and no model, with the reason; 1 case as signal, hypothesis, what was not
    measured and a person's decision; links to the code and its test; what one reading a day cannot see; the
    read-only line; no clock time; and, while the causes of the 3 real events are not explained, no measured row."""
    p = []
    baixo = texto.lower()
    for frase in ("fixed rules", "no model", "20 days", "one server", "train", "test"):
        if frase not in baixo:
            p.append(f"falta: {frase}")
    caso = _secao(texto, "One case") or ""
    p += [f"caso sem {x}" for x in CASO_AIOPS if x not in caso]
    alvos = LINK.findall(texto)
    if "../operacao.py" not in alvos:
        p.append("sem link para o código")
    if not any(re.search(r"tests/test_\w+\.py", a) for a in alvos):
        p.append("sem link para o teste")
    if _secao(texto, "What the daily reading cannot see") is None:
        p.append("falta a parte What the daily reading cannot see")
    if "Read only: 0 alerts, 0 actions" not in texto:
        p.append("falta: Read only: 0 alerts, 0 actions")
    p += [f"hora: {h}" for h in HORA.findall(texto)]
    p += [f"linha medida: {l.strip()}" for l in texto.splitlines()
          if l.lstrip().startswith("|") and _celulas(l)[-1:] == ["measured"]]
    return p


class TestDocsOperacao(unittest.TestCase):
    def test_VT28_readme_mostra_o_comando_de_operacao(self):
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

    def test_VT29_pagina_de_operacao(self):
        """T-VT-29: `docs/aiops.md` follows its rules, record 0007 compares with the hosted service and its 14 days, and the step has a plan page"""
        self.assertEqual(problemas_aiops(_ler("docs/aiops.md")), [])
        regs = list((RAIZ / "docs" / "decisions").glob("0007-*.md"))
        self.assertEqual(len(regs), 1)
        t = regs[0].read_text(encoding="utf-8")
        for frase in ("Grafana Cloud", "14 days", "20 days"):
            self.assertIn(frase, t)
        self.assertTrue((RAIZ / "docs" / "plans" / "aiops.md").exists())

    def test_VT30_pagina_de_operacao_errada(self):
        """T-VT-30: the daily-readings page with a clock time, a measured row, a case without a part or without the read-only line is caught"""
        ok = ("Fixed rules, no model: 20 days of one server are too few to train or to test one.\n"
              "[c](../operacao.py) [t](../tests/test_ao_s4.py)\n"
              "## One case\nSignal: a\nHypothesis: b\nNot measured: c\nDecision by a person: d\n"
              "## What the daily reading cannot see\nx\nRead only: 0 alerts, 0 actions\n"
              "| 1 | a | b | c | fictitious |\n")
        self.assertEqual(problemas_aiops(ok), [])
        self.assertIn("hora: 14:32", problemas_aiops(ok + "at 14:32\n"))
        self.assertTrue(problemas_aiops(ok.replace("| fictitious |", "| measured |")))
        self.assertIn("caso sem Hypothesis:", problemas_aiops(ok.replace("Hypothesis: b\n", "")))
        self.assertTrue(problemas_aiops(ok.replace("Read only: 0 alerts, 0 actions", "")))
        self.assertTrue(problemas_aiops(ok.replace("no model", "a model")))


LEITURA_AMEACAS = "Reading: 1 has, 6 partial, 1 has not."
O_QUE_O_FILHO_AINDA_TEM = ("network", "files of the same user", "credential", "kernel")


def problemas_ameacas(texto):
    """The threat model: the reading line unchanged, layer 1 still `has not`, the states 1 has, 6 partial, 1 has not,
    and rows 4, 5 and 6 naming the PDF child, what it limits and what it still has."""
    p = [] if LEITURA_AMEACAS in texto else ["linha Reading mudou"]
    linhas = {}
    for l in texto.splitlines():
        c = _celulas(l) if l.lstrip().startswith("|") else []
        if len(c) == 7 and c[0].isdigit():
            linhas[int(c[0])] = c
    estados = sorted(c[2] for c in linhas.values())
    if estados != sorted(["has", "has not"] + ["partial"] * 6):
        p.append(f"estados: {estados}")
    if linhas.get(1, [None] * 3)[2] != "has not":
        p.append("camada 1 não está em has not")
    for n in (4, 5, 6):
        c = linhas.get(n)
        if c is None:
            p.append(f"falta a linha {n}")
            continue
        if "leitor_isolado.py" not in c[5] or not re.search(r"T-LI-\d\d", c[6]):
            p.append(f"linha {n}: sem leitor_isolado.py e T-LI")
        if "child" not in c[3]:
            p.append(f"linha {n}: não diz o que o filho faz")
    baixo = " ".join(" ".join(linhas.get(n, [])) for n in (4, 5, 6)).lower()
    p += [f"não diz que o filho ainda tem: {x}" for x in O_QUE_O_FILHO_AINDA_TEM if x not in baixo]
    return p


def problemas_isolamento(texto):
    """The isolation page: 1 table of limit, test and what it does not contain, each row naming a T-LI test; the sentence
    that the tests are limit tests, not attack tests; links to the code and its test; what the child still has."""
    p = []
    achou = False
    cab = None
    for l in texto.splitlines():
        if not l.lstrip().startswith("|"):
            cab = None
            continue
        c = _celulas(l)
        if cab is None:
            cab = [x.lower() for x in c]
            if cab == ["limit", "test", "what it does not contain"]:
                achou = True
            continue
        if cab == ["limit", "test", "what it does not contain"] and not set("".join(c)) <= set("-: "):
            if not re.search(r"T-LI-\d\d", c[1]):
                p.append(f"limite sem teste: {l.strip()}")
    if not achou:
        p.append("sem tabela limit, test, what it does not contain")
    if "limit tests, not attack tests" not in texto:
        p.append("falta: limit tests, not attack tests")
    alvos = LINK.findall(texto)
    for a in ("../leitor_isolado.py", "../tests/test_li_s5.py"):
        if a not in alvos:
            p.append(f"sem link: {a}")
    baixo = texto.lower()
    p += [f"não diz que o filho ainda tem: {x}" for x in O_QUE_O_FILHO_AINDA_TEM if x not in baixo]
    return p


class TestDocsIsolamento(unittest.TestCase):
    def test_VT31_modelo_de_ameacas(self):
        """T-VT-31: the threat model keeps its reading and layer 1, and rows 4, 5 and 6 name the PDF child and what it still has"""
        self.assertEqual(problemas_ameacas(_ler("threat-model.md")), [])

    def test_VT32_pagina_de_isolamento(self):
        """T-VT-32: `docs/isolation.md` follows its rules, record 0008 compares the child with Modal, E2B and gVisor and says when to buy, and the step has a plan page"""
        self.assertEqual(problemas_isolamento(_ler("docs/isolation.md")), [])
        regs = list((RAIZ / "docs" / "decisions").glob("0008-*.md"))
        self.assertEqual(len(regs), 1)
        t = regs[0].read_text(encoding="utf-8")
        for frase in ("Modal", "E2B", "gVisor", "code from third parties", "documents from strangers"):
            self.assertIn(frase, t)
        self.assertTrue((RAIZ / "docs" / "plans" / "isolation.md").exists())

    def test_VT33_ameacas_e_isolamento_errados(self):
        """T-VT-33: a changed reading line, layer 1 moved to partial, a row without the child, a missing "kernel" or an isolation page without the limit-test sentence is caught"""
        tm = _ler("threat-model.md")
        self.assertEqual(problemas_ameacas(tm), [])
        self.assertIn("linha Reading mudou", problemas_ameacas(tm.replace(LEITURA_AMEACAS, "Reading: 2 has, 5 partial, 1 has not.")))
        self.assertTrue(problemas_ameacas(tm.replace("| 1 | process | has not |", "| 1 | process | partial |")))
        self.assertTrue(problemas_ameacas(tm.replace("kernel", "core")))
        self.assertTrue(problemas_ameacas(tm.replace("leitor_isolado.py", "ingest.py")))
        iso = _ler("docs/isolation.md")
        self.assertEqual(problemas_isolamento(iso), [])
        self.assertIn("falta: limit tests, not attack tests", problemas_isolamento(iso.replace("limit tests, not attack tests", "tests")))
        self.assertTrue(problemas_isolamento(iso.replace("T-LI-03", "none")))



if __name__ == "__main__":
    unittest.main()
