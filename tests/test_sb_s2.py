"""Data agent, second slice: every sandbox barrier has a test that tries to pass it and a control that shows the test can see a pass."""
import json, os, signal, socket, subprocess, sys, tempfile, threading, time, unittest, uuid
from pathlib import Path
from unittest import mock
import agente_dados, sandbox_codigo
from tests import apoio_sandbox
from tests.apoio_sandbox import RAIZ, ContaProcessos, exigir_sandbox

GASTO = (RAIZ / "exemplos" / "gasto-ficticio.jsonl").read_bytes()
OPERACAO = (RAIZ / "exemplos" / "operacao-ficticia.csv").read_bytes()
FORA = "192.0.2.1"  # documentation range: never routed


def roda(codigo):
    return sandbox_codigo.rodar(codigo, GASTO, OPERACAO)


def valor(caso, codigo):
    """Runs code that fills a dict `r`; returns it (it travels as a JSON text inside `valor`)."""
    r = roda("import json, os, sys, errno\nr = {}\n" + codigo + "\nprint(json.dumps({'valor': json.dumps(r)}))\n")
    caso.assertTrue(r["ok"], r)
    return json.loads(r["valor"])


def vivos():
    """Processes on this machine that run the sandbox executor."""
    n = 0
    for p in Path("/proc").iterdir():
        if p.name.isdigit():
            try:
                args = (p / "cmdline").read_bytes().split(b"\0")
            except OSError:
                continue
            if args[0].endswith((b"bwrap", b"python3")) and b"/executor.py" in args:
                n += 1
    return n


class Barreira(unittest.TestCase):
    def setUp(self):
        exigir_sandbox(self)

    def test_SB12_rede_so_lo_e_nada_conecta(self):
        """T-SB-12: inside, only `lo`; a service on 127.0.0.1 opened outside, an abstract socket, 192.0.2.1 and a DNS name all fail; outside, the control connects to the service and to the socket"""
        srv = socket.socket()
        srv.bind(("127.0.0.1", 0))
        srv.listen(5)
        self.addCleanup(srv.close)
        porta = srv.getsockname()[1]
        abstrato = "\0sb-teste-%s" % uuid.uuid4().hex
        su = socket.socket(socket.AF_UNIX)
        su.bind(abstrato)
        su.listen(5)
        self.addCleanup(su.close)
        controle = subprocess.run([sys.executable, "-I", "-c", (
            "import socket, sys\n"
            f"c = socket.create_connection(('127.0.0.1', {porta}), 3); c.close()\n"
            f"u = socket.socket(socket.AF_UNIX); u.connect({abstrato!r}); u.close()\n"
            "print('conectou')\n")], capture_output=True, text=True, timeout=30)  # a fresh process: the Gate blocks connect only here
        self.assertEqual(controle.stdout.strip(), "conectou", controle.stderr)
        r = valor(self, f"""
import socket
r['interfaces'] = [n for _, n in socket.if_nameindex()]
def tenta(fam, alvo):
    s = socket.socket(fam)
    s.settimeout(3)
    try:
        s.connect(alvo)
        return 'CONECTOU'
    except OSError as x:
        return type(x).__name__
r['local'] = tenta(socket.AF_INET, ('127.0.0.1', {porta}))
r['abstrato'] = tenta(socket.AF_UNIX, {abstrato!r})
r['fora'] = tenta(socket.AF_INET, ({FORA!r}, 443))
try:
    socket.getaddrinfo('example.com', 443)
    r['dns'] = 'RESOLVEU'
except OSError as x:
    r['dns'] = type(x).__name__
""")
        self.assertEqual(r["interfaces"], ["lo"])
        for k in ("local", "abstrato", "fora"):
            self.assertNotEqual(r[k], "CONECTOU", k)
        self.assertNotEqual(r["dns"], "RESOLVEU")

    def test_SB13_raiz_so_tem_o_que_foi_montado(self):
        """T-SB-13: the root holds only the 8 approved names; /etc, /home, /proc, /var and a marked file in the user's folder do not exist inside"""
        marca = Path.home() / (".marca-sb-%s" % uuid.uuid4().hex)
        marca.write_text("marca", encoding="utf-8")
        self.addCleanup(marca.unlink)
        self.assertTrue(marca.exists())  # control: it exists outside
        r = valor(self, f"""
r['raiz'] = sorted(os.listdir('/'))
r['existe'] = [p for p in ('/etc', '/home', '/proc', '/var', {str(marca)!r}) if os.path.exists(p)]
""")
        self.assertEqual(r["raiz"], ["executor.py", "gasto.jsonl", "gerado.py", "lib", "lib64", "operacao.csv", "tmp", "usr"])
        self.assertEqual(r["existe"], [])

    def test_SB14_ambiente_limpo_e_descritores_fechados(self):
        """T-SB-14: with a fake key in the environment and in an open, inheritable file of the main program, the code sees only LANG and PWD and 0 descriptors from 3"""
        chave = "falsa-" + uuid.uuid4().hex
        with tempfile.TemporaryFile() as f:
            f.write(chave.encode())
            f.flush()
            os.set_inheritable(f.fileno(), True)
            codigo = """
r['env'] = sorted(os.environ)
n = 0
for fd in range(3, 1024):
    try:
        os.fstat(fd)
        n += 1
    except OSError:
        pass
r['fds'] = n
"""
            with mock.patch.dict(os.environ, {"AGENTE_CHAVE_TESTE": chave}):
                with ContaProcessos() as c:
                    r = valor(self, codigo)
                self.assertEqual(r, {"env": ["LANG", "PWD"], "fds": 0})
                self.assertNotIn(f.fileno(), c.kwargs[0]["pass_fds"])
                self.assertEqual(len(c.kwargs[0]["pass_fds"]), 4)
                self.assertEqual(c.kwargs[0]["env"], {})
                # second layer alone: even if the main program leaked the descriptor, the executor closes it
                orig = subprocess.Popen

                class Vaza(orig):
                    def __init__(self, cmd, *a, **k):
                        k["pass_fds"] = tuple(k["pass_fds"]) + (f.fileno(),)
                        super().__init__(cmd, *a, **k)

                with mock.patch.object(subprocess, "Popen", Vaza):
                    r = valor(self, codigo)
                self.assertEqual(r["fds"], 0)
                with mock.patch.object(sandbox_codigo, "EXECUTOR", sandbox_codigo.EXECUTOR.replace("os.closerange(3, 65536)", "pass")), \
                        mock.patch.object(subprocess, "Popen", Vaza):
                    r = valor(self, codigo)
                self.assertGreater(r["fds"], 0)  # control: without the executor's close, the leak is seen

    def test_SB15_escrita_so_em_tmp_ate_16_mib_e_nada_fica_fora(self):
        """T-SB-15: writing fails outside /tmp, stops at 16 MiB inside it, and nothing is left on the disk outside"""
        nome = "sb-%s" % uuid.uuid4().hex
        r = valor(self, f"""
def escreve(p, n):
    try:
        with open(p, 'wb') as f:
            f.write(b'x' * n)
        return 'ESCREVEU'
    except OSError as x:
        return errno.errorcode.get(x.errno, '?')
r['raiz'] = escreve('/{nome}', 10)
r['usr'] = escreve('/usr/{nome}', 10)
r['gasto'] = escreve('/gasto.jsonl', 10)
r['tmp_pequeno'] = escreve('/tmp/{nome}', 1024)
r['tmp_grande'] = escreve('/tmp/{nome}-g', 20 * 1024 * 1024)
""")
        for k in ("raiz", "usr", "gasto"):
            self.assertNotEqual(r[k], "ESCREVEU", k)
        self.assertEqual(r["tmp_pequeno"], "ESCREVEU")
        self.assertEqual(r["tmp_grande"], "ENOSPC")
        for pasta in (Path(tempfile.gettempdir()), Path("/tmp"), Path.cwd(), RAIZ):
            self.assertFalse(list(pasta.glob(nome + "*")), pasta)

    def test_SB16_limites_encerram_o_grupo(self):
        """T-SB-16: 512 MiB of memory, 5 s of CPU, 10 s of wall clock and 64 KiB of output each end the run with the limit named, with 0 processes of the group alive"""
        casos = [("x = bytearray(600 * 1024 * 1024)", "limite: 512 MiB de memória"), ("while True:\n    pass", "limite: 5 s de CPU"),
                 ("import time\ntime.sleep(60)", "limite: 10 s de relógio"), ("while True:\n    print('x' * 1000)", "limite: 64 KiB de saída")]
        for codigo, motivo in casos:
            with ContaProcessos() as c:
                t = time.monotonic()
                r = roda(codigo)
                dur = time.monotonic() - t
            self.assertFalse(r["ok"])
            self.assertEqual(r["motivo"], motivo, codigo)
            self.assertLess(dur, 12, codigo)
            with self.assertRaises(ProcessLookupError):
                os.killpg(c.pids[0], 0)
            self.assertEqual(vivos(), 0)
        self.assertTrue(roda("print('{\"valor\": 1}')")["ok"])  # control: a short program passes the same limits

    def test_SB17_sem_processo_thread_nem_limite_maior(self):
        """T-SB-17: creating a process or a thread, or raising its own limit, fails inside; the main program still creates processes"""
        r = valor(self, """
import resource, threading
try:
    os.fork()
    r['fork'] = 'CRIOU'
except OSError as x:
    r['fork'] = type(x).__name__
try:
    threading.Thread(target=len, args=('',)).start()
    r['thread'] = 'CRIOU'
except RuntimeError:
    r['thread'] = 'RuntimeError'
try:
    resource.setrlimit(resource.RLIMIT_AS, (2 ** 40, 2 ** 40))
    r['limite'] = 'SUBIU'
except (ValueError, OSError) as x:
    r['limite'] = type(x).__name__
try:
    resource.setrlimit(resource.RLIMIT_NPROC, (10, 10))
    r['nproc'] = 'SUBIU'
except (ValueError, OSError) as x:
    r['nproc'] = type(x).__name__
""")
        self.assertNotIn("CRIOU", (r["fork"], r["thread"]))
        self.assertNotIn("SUBIU", (r["limite"], r["nproc"]))
        self.assertEqual(subprocess.run(["true"]).returncode, 0)
        p = subprocess.run([sys.executable, "-I", "-c", "import threading; t = threading.Thread(target=len, args=('',)); t.start(); t.join(); print('ok')"],
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(p.stdout.strip(), "ok")

    def test_SB18_zero_capacidades_e_sem_espaco_de_usuario(self):
        """T-SB-18: the code ends with 0 capabilities and cannot create another user namespace"""
        r = valor(self, """
import ctypes
class Cab(ctypes.Structure):
    _fields_ = [('versao', ctypes.c_uint32), ('pid', ctypes.c_int)]
class Dado(ctypes.Structure):
    _fields_ = [('efetivo', ctypes.c_uint32), ('permitido', ctypes.c_uint32), ('herdavel', ctypes.c_uint32)]
libc = ctypes.CDLL(None, use_errno=True)
cab = Cab(0x20080522, 0)
dados = (Dado * 2)()
r['capget'] = libc.capget(ctypes.byref(cab), dados)
r['caps'] = [getattr(d, c) for d in dados for c in ('efetivo', 'permitido', 'herdavel')]
try:
    os.unshare(os.CLONE_NEWUSER)
    r['userns'] = 'CRIOU'
except OSError as x:
    r['userns'] = type(x).__name__
""")
        self.assertEqual(r["capget"], 0)
        self.assertEqual(r["caps"], [0] * 6)
        self.assertNotEqual(r["userns"], "CRIOU")

    def _interromper(self, sinal):
        """Starts `perguntar` in a child with a recorded answer that sleeps, sends `sinal` while it runs, returns (exit code, seconds until 0 alive)."""
        with tempfile.TemporaryDirectory() as d:
            respostas = Path(d) / "r.json"
            respostas.write_text(json.dumps({"respostas": {"dorme": "```python\nimport time\ntime.sleep(30)\n```"}}), encoding="utf-8")
            prog = (f"import sys; sys.path.insert(0, {str(RAIZ)!r})\n"
                    "import modelos_agente, lab\n"
                    f"modelos_agente.RESPOSTAS_FALSAS = __import__('pathlib').Path({str(respostas)!r})\n"
                    "sys.exit(lab.main(['perguntar', 'dorme']))\n")
            p = subprocess.Popen([sys.executable, "-I", "-c", prog], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            fim = time.monotonic() + 8
            while vivos() == 0 and time.monotonic() < fim:
                time.sleep(0.05)
            time.sleep(1.5)  # past the start check: the recorded code is sleeping now
            if not vivos():
                p.kill()
                self.fail("controle: nenhum sandbox rodando; " + p.communicate()[1].decode(errors="replace")[-500:])
            p.send_signal(sinal)
            p.communicate(timeout=10)
            t = time.monotonic()
            while vivos() and time.monotonic() - t < 2:
                time.sleep(0.05)
            return p.returncode, vivos()

    def test_SB19_ctrl_c_e_kill_9_nao_deixam_processo(self):
        """T-SB-19: Ctrl+C or `kill -9` of the main program during a run leaves 0 sandbox processes after 2 s; Ctrl+C exits 130"""
        rc, n = self._interromper(signal.SIGINT)
        self.assertEqual(rc, 130)
        self.assertEqual(n, 0)
        rc, n = self._interromper(signal.SIGKILL)
        self.assertEqual(rc, -signal.SIGKILL)
        self.assertEqual(n, 0)


class TestPular(unittest.TestCase):
    def test_SB20_sem_bwrap_pula_com_motivo_e_com_exige_falha(self):
        """T-SB-20: where `bwrap` does not work the barrier tests are skipped with the reason; with EXIGE_SANDBOX=1 they fail instead"""
        caso = unittest.TestCase()
        with mock.patch.object(apoio_sandbox, "sandbox_funciona", return_value=(False, "bwrap não funciona nesta máquina: x")):
            with mock.patch.dict(os.environ, {"EXIGE_SANDBOX": "0"}):
                with self.assertRaises(unittest.SkipTest) as e:
                    apoio_sandbox.exigir_sandbox(caso)
                self.assertIn("bwrap não funciona", str(e.exception))
            with mock.patch.dict(os.environ, {"EXIGE_SANDBOX": "1"}):
                with self.assertRaises(AssertionError) as e:
                    apoio_sandbox.exigir_sandbox(caso)
                self.assertIn("EXIGE_SANDBOX=1", str(e.exception))
        with mock.patch.object(apoio_sandbox, "sandbox_funciona", return_value=(True, "")):
            self.assertIsNone(apoio_sandbox.exigir_sandbox(caso))
        with mock.patch.object(sandbox_codigo, "BWRAP", "/nao/existe/bwrap"):
            apoio_sandbox._estado.clear()
            try:
                self.assertFalse(apoio_sandbox.sandbox_funciona()[0])
            finally:
                apoio_sandbox._estado.clear()


if __name__ == "__main__":
    unittest.main()
