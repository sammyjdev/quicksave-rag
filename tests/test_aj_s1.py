"""The public test run cannot pass with a skipped barrier test, and no workflow can write, read a secret or run an
action that is not pinned. Points 3 (isolation) and 4 (keys) of the test rule."""
import os, re, subprocess, sys, tempfile, unittest
from pathlib import Path
from tests.test_docs import RAIZ, _ler

WORKFLOWS = RAIZ / ".github" / "workflows"
RESUMO = RAIZ / "tests" / "resumo_ci.py"
COMANDO_TESTES = ".venv/bin/python -I -m unittest discover -s tests -t ."
ACAO_FIXA = re.compile(r"^[\w.-]+/[\w./-]+@[0-9a-f]{40}$")


def passos(texto):
    """The steps of the first job, each as (comments just above it, its own lines)."""
    corpo = texto.split("\n    steps:\n", 1)[-1]
    lista, comentarios = [], []
    for l in corpo.splitlines():
        if re.match(r"^      #", l):
            comentarios.append(l)
        elif re.match(r"^      - ", l):
            lista.append((comentarios, [l]))
            comentarios = []
        elif lista and l.startswith("        "):
            lista[-1][1].append(l)
    return [(c, "\n".join(ls)) for c, ls in lista]


def _indice(lista, trecho):
    return next((i for i, (_, s) in enumerate(lista) if trecho in s), None)


def problemas_permissoes(texto):
    """A workflow needs exactly 1 `permissions:` block, at the top, with only `contents: read`."""
    blocos = list(re.finditer(r"(?m)^([ ]*)permissions:[^\n]*\n?((?:\1[ ]+[^\n]*\n?)*)", texto))
    if len(blocos) != 1:
        return [f"{len(blocos)} blocos permissions"]
    b = blocos[0]
    linhas = [l.strip() for l in b.group(2).splitlines() if l.strip() and not l.strip().startswith("#")]
    p = []
    if b.group(1) != "" or b.group(0).split(":", 1)[1].split("\n", 1)[0].strip():
        p.append("permissions fora do topo ou na mesma linha")
    if linhas != ["contents: read"]:
        p.append(f"permissions: {linhas}")
    return p


def problemas_chaves(texto):
    """What lets a workflow leak a key: write permission, a secret read, or an action not pinned by its sha."""
    p = problemas_permissoes(texto)
    if re.search(r"\bsecrets\.", texto):
        p.append("lê segredo")
    for acao in re.findall(r"(?m)^\s*-?\s*uses:\s*(\S+)", texto):
        if not ACAO_FIXA.match(acao):
            p.append(f"action sem sha: {acao}")
    return p


def rodar_resumo(log, d):
    resumo = Path(d) / "summary.md"
    env = {"PATH": os.environ.get("PATH", ""), "LANG": "C.UTF-8", "GITHUB_STEP_SUMMARY": str(resumo)}
    r = subprocess.run([sys.executable, "-I", str(RESUMO), str(log)], capture_output=True, text=True, env=env, timeout=60)
    return r.returncode, resumo.read_text(encoding="utf-8") if resumo.exists() else "", r.stdout


LOG_OK = "test_a (tests.x.A.test_a) ... ok\n\n----------------------------------------------------------------------\nRan 382 tests in 234.412s\n\nOK\n"
LOG_PULADOS = ("test_a (tests.x.A.test_a) ... skipped 'bwrap não funciona nesta máquina: x'\n"
               "test_b (tests.x.A.test_b) ... skipped 'bwrap não funciona nesta máquina: x'\n"
               "test_c (tests.y.B.test_c)\nT-MV-52: docstring ... skipped 'unshare --user --map-root-user --net não funciona neste ambiente'\n"
               "\n----------------------------------------------------------------------\nRan 382 tests in 1.0s\n\nOK (skipped=3)\n")
WF_OK = ("name: x\non:\n  pull_request:\npermissions:\n  contents: read\njobs:\n  a:\n    runs-on: ubuntu-24.04\n    steps:\n"
         "      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262 # v4.4.0\n      - run: true\n")


class TestIsolamentoNoCI(unittest.TestCase):
    def caso_isolamento_ci_roda_as_barreiras_sem_pular(self):
        """Given the test workflow, when it runs, then the tests run with EXIGE_SANDBOX=1 under bash with their log
        written by tee, and the summary step reads that same log afterwards, always"""
        lista = passos(_ler(".github/workflows/tests.yml"))
        i, j = _indice(lista, COMANDO_TESTES), _indice(lista, "tests/resumo_ci.py test.log")
        self.assertIsNotNone(i)
        s = lista[i][1]
        self.assertRegex(s, r"(?m)^        shell: bash\s*$")
        self.assertRegex(s, r"(?m)^        env:\s*\n          EXIGE_SANDBOX: \"1\"\s*$")
        self.assertRegex(s, r"2>&1 \| tee test\.log\s*$")
        self.assertIsNotNone(j)
        self.assertGreater(j, i)
        self.assertRegex(lista[j][1], r"(?m)^        if: always\(\)\s*$")


class TestIsolamentoResumo(unittest.TestCase):
    def caso_isolamento_resumo_do_ci_fica_vermelho_se_um_teste_pula(self):
        """Given the log of a test run, when the summary reads it, then 0 skipped exits 0 with "N tests, 0 skipped",
        a missing log or one without a result exits 1 with "no test result found", and a skipped test exits 1 with
        its reason, T-MV-52's unshare reason included"""
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)

            def log(texto):
                (d / "test.log").write_text(texto, encoding="utf-8")
                return d / "test.log"

            with self.subTest(caso="0 pulados"):
                rc, resumo, _ = rodar_resumo(log(LOG_OK), d)
                self.assertEqual(rc, 0)
                self.assertIn("382 tests, 0 skipped", resumo)
            for nome, caminho in (("sem log", d / "falta.log"), ("sem resultado", log("Traceback (most recent call last):\nImportError: x\n"))):
                with self.subTest(caso=nome):
                    rc, resumo, out = rodar_resumo(caminho, d)
                    self.assertEqual(rc, 1)
                    self.assertIn("no test result found", resumo)
                    self.assertIn("no test result found", out)
            with self.subTest(caso="pulados"):
                rc, resumo, _ = rodar_resumo(log(LOG_PULADOS), d)
                self.assertEqual(rc, 1)
                self.assertIn("382 tests, 3 skipped", resumo)
                motivos = [l for l in resumo.splitlines() if l.startswith("- ")]
                self.assertEqual(len(motivos), 2, resumo)
                self.assertIn("2 x bwrap não funciona nesta máquina: x", motivos[0])
                self.assertIn("1 x unshare --user --map-root-user --net", motivos[1])


class TestChavesNosWorkflows(unittest.TestCase):
    def caso_chaves_workflows_so_leem_sem_segredo_e_com_actions_fixas(self):
        """Given every workflow, when it is read, then it has 1 `permissions:` block with only `contents: read`,
        reads no secret and pins every action by its sha; a workflow with no block, write, a second block, write-all,
        a secret or an action by tag is caught"""
        arquivos = sorted(WORKFLOWS.glob("*.y*ml"))
        self.assertTrue(arquivos)
        for f in arquivos:
            with self.subTest(f=f.name):
                self.assertEqual(problemas_chaves(f.read_text(encoding="utf-8")), [])
        self.assertEqual(problemas_chaves(WF_OK), [])
        ruins = {
            "sem bloco": WF_OK.replace("permissions:\n  contents: read\n", ""),
            "write": WF_OK.replace("contents: read", "contents: write"),
            "write a mais": WF_OK.replace("contents: read", "contents: read\n  security-events: write"),
            "segundo bloco no job": WF_OK.replace("    runs-on:", "    permissions:\n      contents: read\n    runs-on:"),
            "write-all": WF_OK.replace("permissions:\n  contents: read", "permissions: write-all"),
            "segredo": WF_OK.replace("      - run: true\n", "      - run: true\n        env:\n          K: ${{ secrets.K }}\n"),
            "action sem sha": WF_OK.replace("actions/checkout@11d5960a326750d5838078e36cf38b85af677262", "actions/checkout@v4"),
        }
        for nome, texto in ruins.items():
            with self.subTest(caso=nome):
                self.assertNotEqual(texto, WF_OK)
                self.assertTrue(problemas_chaves(texto))


if __name__ == "__main__":
    unittest.main()
