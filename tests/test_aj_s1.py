"""Public test run: the runner gets bwrap, the barrier tests fail instead of being skipped, a summary step reports the
skipped tests, every workflow is read-only, and record 0010 says why."""
import os, re, subprocess, sys, tempfile, unittest
from pathlib import Path
from tests.test_docs import RAIZ, LINK, _ler, _secao, problemas_compra

WORKFLOWS = RAIZ / ".github" / "workflows"
RESUMO = RAIZ / "tests" / "resumo_ci.py"
COMANDOS = ("python3.12 -m venv .venv", ".venv/bin/python -m pip install -r requirements-test.txt",
            ".venv/bin/python -I -m unittest discover -s tests -t .")
LIBERA = "sudo sysctl -w kernel.apparmor_restrict_unprivileged_userns=0"
FALHA_ONDE_PULA = "fails where a plain clone skips"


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


class TestWorkflowDeTestes(unittest.TestCase):
    def setUp(self):
        self.wf = _ler(".github/workflows/tests.yml")
        self.passos = passos(self.wf)

    def test_AJ01_runner_com_bwrap(self):
        """T-AJ-01: the job runs on ubuntu-24.04 and, before the 3 commands, has a named step that installs bubblewrap by apt and a named step that turns the user namespace lock off, each with a comment"""
        self.assertEqual(re.findall(r"runs-on:\s*(\S+)", self.wf), ["ubuntu-24.04"])
        primeiro = min(_indice(self.passos, c) for c in COMANDOS)
        for trecho in (re.compile(r"apt-get install -y bubblewrap"), re.compile(re.escape(LIBERA))):
            with self.subTest(t=trecho.pattern):
                achados = [i for i, (_, s) in enumerate(self.passos) if trecho.search(s)]
                self.assertEqual(len(achados), 1)
                coment, s = self.passos[achados[0]]
                self.assertLess(achados[0], primeiro)
                self.assertRegex(s, r"(?m)^      - name: \S")
                self.assertTrue(coment and all(len(c.strip()) > 10 for c in coment), coment)

    def test_AJ02_passo_dos_testes(self):
        """T-AJ-02: the test step has EXIGE_SANDBOX "1", `shell: bash` and its log written by tee"""
        i = _indice(self.passos, COMANDOS[2])
        self.assertIsNotNone(i)
        s = self.passos[i][1]
        self.assertRegex(s, r"(?m)^        shell: bash\s*$")
        self.assertRegex(s, r"(?m)^        env:\s*\n          EXIGE_SANDBOX: \"1\"\s*$")
        self.assertRegex(s, r"2>&1 \| tee test\.log\s*$")

    def test_AJ04b_passo_do_resumo_roda_sempre(self):
        """T-AJ-04: the summary step runs after the tests, always, on the same log"""
        i, j = _indice(self.passos, COMANDOS[2]), _indice(self.passos, "tests/resumo_ci.py test.log")
        self.assertIsNotNone(j)
        self.assertGreater(j, i)
        self.assertRegex(self.passos[j][1], r"(?m)^        if: always\(\)\s*$")


class TestResumoCI(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.d = Path(d.name)

    def log(self, texto):
        p = self.d / "test.log"
        p.write_text(texto, encoding="utf-8")
        return p

    def test_AJ03_zero_pulados(self):
        """T-AJ-03: a log with "Ran N tests" and 0 skipped writes "N tests, 0 skipped" to the run summary and exits 0"""
        rc, resumo, _ = rodar_resumo(self.log(LOG_OK), self.d)
        self.assertEqual(rc, 0)
        self.assertIn("382 tests, 0 skipped", resumo)
        rc, resumo, _ = rodar_resumo(self.log(LOG_OK.replace("382 tests", "1 test")), self.d)
        self.assertEqual((rc, "1 tests, 0 skipped" in resumo), (0, True))

    def test_AJ04_sem_resultado(self):
        """T-AJ-04: a missing log, or a log without "Ran N tests", exits 1 with "no test result found\""""
        for log in (self.d / "falta.log", self.log("Traceback (most recent call last):\nImportError: x\n")):
            with self.subTest(log=log.name):
                rc, resumo, out = rodar_resumo(log, self.d)
                self.assertEqual(rc, 1)
                self.assertIn("no test result found", resumo)
                self.assertIn("no test result found", out)

    def test_AJ05_pulados_com_motivo(self):
        """T-AJ-05: 1 or more skipped tests exit 1 with the total and 1 line per reason, T-MV-52's unshare reason included"""
        rc, resumo, _ = rodar_resumo(self.log(LOG_PULADOS), self.d)
        self.assertEqual(rc, 1)
        self.assertIn("382 tests, 3 skipped", resumo)
        motivos = [l for l in resumo.splitlines() if l.startswith("- ")]
        self.assertEqual(len(motivos), 2, resumo)
        self.assertIn("2 x bwrap não funciona nesta máquina: x", motivos[0])
        self.assertIn("1 x unshare --user --map-root-user --net", motivos[1])
        rc, resumo, _ = rodar_resumo(self.log("\nRan 5 tests in 1s\n\nOK (skipped=1)\n"), self.d)
        self.assertEqual(rc, 1)
        self.assertIn("5 tests, 1 skipped", resumo)
        self.assertIn("- 1 x reason not in the log", resumo)


WF_PERM_OK = "name: x\non:\n  pull_request:\npermissions:\n  contents: read\njobs:\n  a:\n    runs-on: ubuntu-24.04\n    steps:\n      - run: true\n"


class TestPermissoes(unittest.TestCase):
    def test_AJ06_todo_workflow_so_le(self):
        """T-AJ-06: every workflow has exactly 1 `permissions:` block with only `contents: read`; no block, `write` and a second block in the job are caught"""
        arquivos = sorted(WORKFLOWS.glob("*.y*ml"))
        self.assertTrue(arquivos)
        for f in arquivos:
            with self.subTest(f=f.name):
                self.assertEqual(problemas_permissoes(f.read_text(encoding="utf-8")), [])
        self.assertEqual(problemas_permissoes(WF_PERM_OK), [])
        self.assertTrue(problemas_permissoes(WF_PERM_OK.replace("permissions:\n  contents: read\n", "")))
        self.assertTrue(problemas_permissoes(WF_PERM_OK.replace("contents: read", "contents: write")))
        self.assertTrue(problemas_permissoes(WF_PERM_OK.replace("contents: read", "contents: read\n  security-events: write")))
        segundo = WF_PERM_OK.replace("    runs-on:", "    permissions:\n      contents: read\n    runs-on:")
        self.assertTrue(problemas_permissoes(segundo))
        self.assertTrue(problemas_permissoes(WF_PERM_OK.replace("permissions:\n  contents: read", "permissions: write-all")))


class TestRegistro0010(unittest.TestCase):
    def test_AJ07_registro_0010_e_textos(self):
        """T-AJ-07: record 0010 follows 0009's format, compares 4 options and says what sudo changes; how-it-was-built and the agent section say the public run fails where a plain clone skips"""
        regs = list((RAIZ / "docs" / "decisions").glob("0010-*.md"))
        self.assertEqual(len(regs), 1)
        t = regs[0].read_text(encoding="utf-8")
        self.assertEqual(problemas_compra(t), [])
        opcoes = [l for l in (_secao(t, "Options") or "").splitlines() if l.startswith("- ")]
        self.assertEqual(len(opcoes), 4)
        for x, o in zip(("skip", "ubuntu-latest", "own machine", "lock turned off"), opcoes):
            self.assertIn(x, o)
        self.assertIn(LIBERA.split("sudo ", 1)[1], t)
        self.assertRegex(t, r"`sudo`[^.]*only on that runner")
        self.assertTrue(any(a.endswith("0009-bubblewrap-for-model-written-code.md") for a in LINK.findall(t)))
        linha = next(l for l in _ler("docs/how-it-was-built.md").splitlines() if l.startswith("| test |"))
        self.assertIn(FALHA_ONDE_PULA, linha)
        self.assertIn(FALHA_ONDE_PULA, _secao(_ler("threat-model.md"), "The data agent"))


if __name__ == "__main__":
    unittest.main()
