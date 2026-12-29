"""Shared helpers for the sandbox tests: skip with a reason where `bwrap` does not work, fail where EXIGE_SANDBOX=1."""
import contextlib, io, os, subprocess, unittest
from pathlib import Path
import lab, sandbox_codigo

RAIZ = Path(__file__).resolve().parent.parent
_estado = {}


def sandbox_funciona():
    """(True, "") or (False, reason); measured once per test run."""
    if "r" not in _estado:
        try:
            sandbox_codigo.pronto()
            _estado["r"] = (True, "")
        except sandbox_codigo.SandboxIndisponivel as e:
            _estado["r"] = (False, f"bwrap não funciona nesta máquina: {e}")
    return _estado["r"]


def exigir_sandbox(caso):
    """Called at the start of every test that runs code in the sandbox."""
    ok, motivo = sandbox_funciona()
    if ok:
        return
    if os.environ.get("EXIGE_SANDBOX") == "1":
        caso.fail("EXIGE_SANDBOX=1: " + motivo)
    raise unittest.SkipTest(motivo)


def rodar_lab(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = lab.main(list(argv))
    return rc, out.getvalue(), err.getvalue()


class ContaProcessos:
    """Counts the processes the code under test creates through subprocess.Popen."""

    def __init__(self):
        self.cmds, self.kwargs, self.pids = [], [], []
        self._orig = subprocess.Popen

    def __enter__(self):
        conta = self

        class Popen(self._orig):
            def __init__(self, cmd, *a, **k):
                conta.cmds.append(list(cmd))
                conta.kwargs.append(dict(k))
                super().__init__(cmd, *a, **k)
                conta.pids.append(self.pid)

        subprocess.Popen = Popen
        return self

    def __exit__(self, *a):
        subprocess.Popen = self._orig
