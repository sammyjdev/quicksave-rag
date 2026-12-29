"""The PDF reader runs in a child process with limits: `leitor_isolado.py`, called by `ingest._extrair`."""
import io, contextlib, os, signal, subprocess, sys, tempfile, time, unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
from tests.pdfmake import make_pdf  # noqa: E402
from tests.test_s1_ingestao import Base, PAGS, MUITAS  # noqa: E402

MIB = 1024 * 1024
SAIDA = 'sys.stdout.write(json.dumps({"versao": "teste", "paginas": %s}))'


def vivos(pgid):
    """Processes still alive (not zombies) in a process group."""
    n = 0
    for d in os.listdir("/proc"):
        if d.isdigit():
            try:
                campos = Path(f"/proc/{d}/stat").read_text().rsplit(")", 1)[1].split()
            except OSError:
                continue
            if int(campos[2]) == pgid and campos[0] != "Z":
                n += 1
    return n


def filhos(pid):
    r = []
    for d in os.listdir("/proc"):
        if d.isdigit():
            try:
                campos = Path(f"/proc/{d}/stat").read_text().rsplit(")", 1)[1].split()
            except OSError:
                continue
            if int(campos[1]) == pid:
                r.append(int(d))
    return r


def motivo(programa, argumento=""):
    import leitor_isolado
    with self_raises(leitor_isolado.LeitorError) as cm:
        leitor_isolado.rodar(programa, argumento)
    return cm


class self_raises:
    def __init__(self, tipo):
        self.tipo, self.erro = tipo, None

    def __enter__(self):
        return self

    def __exit__(self, t, v, tb):
        if t is None:
            raise AssertionError("não parou")
        if not issubclass(t, self.tipo):
            return False
        self.erro = v
        return True


class TestLimites(unittest.TestCase):
    def test_LI01_limites_em_constantes(self):
        """T-LI-01: the child's limits are constants: 1,024 MiB of virtual memory, 120 s of CPU, 180 s of wall clock, 0 bytes written to files, 64 MiB of output"""
        import leitor_isolado as li
        self.assertEqual((li.MEMORIA_MIB, li.CPU_S, li.RELOGIO_S, li.ARQUIVO_BYTES, li.SAIDA_MAX_BYTES),
                         (1024, 120, 180, 0, 64 * MIB))
        self.assertEqual(li.MOTIVOS, ("memória", "tempo de CPU", "tempo de relógio", "saída grande", "saída inválida",
                                      "pdf ilegível"))

    def test_LI02_ambiente_entrada_e_grupo_do_filho(self):
        """T-LI-02: the child runs `python -I` with only `LANG` in its environment, a closed input and its own process group: a fake `LAB_API_KEY` in the parent is not seen"""
        import leitor_isolado
        prog = ("vistos = sorted(os.environ)\n"
                "entrada = sys.stdin.read()\n"
                + SAIDA % "[repr(os.environ.get('LAB_API_KEY')), ','.join(vistos), repr(entrada), "
                          "str(os.getpgid(0) == os.getpid()), str(sys.flags.isolated)]")
        with mock.patch.dict(os.environ, {"LAB_API_KEY": "chave-falsa-do-teste"}):
            paginas, _ = leitor_isolado.rodar(prog, "")
        self.assertEqual(paginas, ["None", "LANG", "''", "True", "1"])

    def test_LI03_memoria(self):
        """T-LI-03: a child that asks for 2 GiB stops with reason `memória`"""
        self.assertEqual(motivo("x = bytearray(2048 * 1024 * 1024)\n" + SAIDA % "[]").erro.motivo, "memória")

    def test_LI04_tempo_de_cpu(self):
        """T-LI-04: a child that spins past the CPU limit stops with reason `tempo de CPU`"""
        import leitor_isolado
        with mock.patch.object(leitor_isolado, "CPU_S", 1):
            self.assertEqual(motivo("while True:\n    pass").erro.motivo, "tempo de CPU")

    def test_LI05_tempo_de_relogio_e_grupo_inteiro(self):
        """T-LI-05: a child that sleeps past the wall clock stops with reason `tempo de relógio`, and 1 s later its group, grandchild included, has 0 live processes"""
        import leitor_isolado
        prog = "if os.fork() == 0:\n    time.sleep(60)\n    os._exit(0)\ntime.sleep(60)"
        with mock.patch.object(leitor_isolado, "RELOGIO_S", 1):
            t0 = time.monotonic()
            e = motivo("import time\n" + prog).erro
        self.assertEqual(e.motivo, "tempo de relógio")
        self.assertLess(time.monotonic() - t0, 10)
        time.sleep(1)
        self.assertEqual(vivos(e.grupo), 0)

    def test_LI06_saida_grande(self):
        """T-LI-06: a child that prints more than the output limit stops with reason `saída grande`"""
        import leitor_isolado
        with mock.patch.object(leitor_isolado, "SAIDA_MAX_BYTES", 1000):
            self.assertEqual(motivo(SAIDA % "['x' * 5000]").erro.motivo, "saída grande")

    def test_LI07_saida_invalida(self):
        """T-LI-07: the output is checked before use: a list with a number in the middle, text that is not JSON or a crash give `saída inválida`"""
        for prog in (SAIDA % "['a', 1, 'b']", "sys.stdout.write('não é json')", "os._exit(1)",
                     'sys.stdout.write(json.dumps({"versao": "x", "paginas": "abc"}))',
                     'sys.stdout.write(json.dumps(["a"]))', "os.kill(os.getpid(), 11)"):
            with self.subTest(prog=prog):
                self.assertEqual(motivo(prog).erro.motivo, "saída inválida")

    def test_LI08_pdf_ilegivel(self):
        """T-LI-08: a file that is not a PDF stops with reason `pdf ilegível`"""
        import leitor_isolado
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "ruim.pdf"
            p.write_bytes(b"isto nao e um pdf\n" * 10)
            with self_raises(leitor_isolado.LeitorError) as cm:
                leitor_isolado.ler(p)
        self.assertEqual(cm.erro.motivo, "pdf ilegível")

    def test_LI09_filho_nao_grava_arquivo(self):
        """T-LI-09: a write to a file in the child fails with `File too large`, and the file keeps 0 bytes"""
        import leitor_isolado
        with tempfile.TemporaryDirectory() as d:
            prog = ("fd = os.open(os.path.join(sys.argv[1], 'x.bin'), os.O_WRONLY | os.O_CREAT)\n"
                    "try:\n    os.write(fd, b'x' * 4096)\n    r = 'gravou'\n"
                    "except OSError as e:\n    r = str(e.errno)\n" + SAIDA % "[r]")
            paginas, _ = leitor_isolado.rodar(prog, d)
            self.assertEqual(paginas, ["27"])
            self.assertEqual(sum(f.stat().st_size for f in Path(d).iterdir()), 0)

    def test_LI10_interromper_o_pai_mata_o_grupo(self):
        """T-LI-10: Ctrl+C in the parent leaves 0 live processes of the child's group 1 s later"""
        prog = ("import sys; sys.path.insert(0, %r); import leitor_isolado\n"
                "leitor_isolado.rodar('import time\\nif os.fork() == 0:\\n    time.sleep(60)\\ntime.sleep(60)', '')\n") % str(RAIZ)
        pai = subprocess.Popen([sys.executable, "-I", "-c", prog], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(lambda: pai.poll() is None and pai.kill())
        grupo = None
        for _ in range(100):
            f = filhos(pai.pid)
            if f and vivos(f[0]) >= 2:
                grupo = f[0]
                break
            time.sleep(0.05)
        self.assertIsNotNone(grupo)
        pai.send_signal(signal.SIGINT)
        pai.wait(timeout=10)
        time.sleep(1)
        self.assertEqual(vivos(grupo), 0)

    def test_LI15_neto_com_a_saida_aberta_e_grupo_morto_antes_de_colher(self):
        """T-LI-15: when the child ends while a grandchild keeps its output open, the parent does not wait for the wall clock: it returns the child's pages, or its reason, and the group has 0 live processes 1 s later; the group is killed while the child is still unreaped"""
        import leitor_isolado
        neto = "if os.fork() == 0:\n    time.sleep(60)\n    os._exit(0)\n"
        matar, vistos = leitor_isolado._matar, []

        def espia(grupo):
            vistos.append(os.waitid(os.P_PID, grupo, os.WEXITED | os.WNOHANG | os.WNOWAIT) is not None)
            matar(grupo)

        with mock.patch.object(leitor_isolado, "RELOGIO_S", 30), mock.patch.object(leitor_isolado, "_matar", espia):
            t0 = time.monotonic()
            paginas, _ = leitor_isolado.rodar("import time\n" + neto + SAIDA % "['ok']", "")
            self.assertEqual(paginas, ["ok"])
            with mock.patch.object(leitor_isolado, "CPU_S", 1):
                e = motivo("import time\n" + neto + "while True:\n    pass").erro
            self.assertEqual(e.motivo, "tempo de CPU")
            self.assertLess(time.monotonic() - t0, 15)
        self.assertEqual(vistos, [True, True])
        time.sleep(1)
        self.assertEqual(vivos(e.grupo), 0)


class TestLeitura(unittest.TestCase):
    def test_LI11_mesmas_paginas_que_a_leitura_direta(self):
        """T-LI-11: the child returns the same pages, in the same order, with the same pypdf version as the direct read of the earlier `_extrair`"""
        import leitor_isolado, pypdf
        with tempfile.TemporaryDirectory() as d:
            for i, pags in enumerate((PAGS, MUITAS, ["", "só uma linha", "a\nb\nc"])):
                with self.subTest(caso=i):
                    p = Path(d) / f"{i}.pdf"
                    p.write_bytes(make_pdf(pags))
                    direto = [(x.extract_text() or "") for x in pypdf.PdfReader(str(p)).pages]
                    self.assertEqual(leitor_isolado.ler(p), (direto, "pypdf", pypdf.__version__))

    def test_LI14_caminho_relativo(self):
        """T-LI-14: a path relative to the parent's folder reads the same pages as the absolute path, through `ler` and through `ingest._extrair`; the child's folder stays `/`"""
        import ingest, leitor_isolado
        volta = os.getcwd()
        self.addCleanup(os.chdir, volta)
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "sub").mkdir()
            (Path(d) / "sub" / "rel.pdf").write_bytes(make_pdf(PAGS))
            absoluto = leitor_isolado.ler(Path(d) / "sub" / "rel.pdf")
            os.chdir(d)
            self.assertEqual(leitor_isolado.ler("sub/rel.pdf"), absoluto)
            self.assertEqual(leitor_isolado.ler(Path("sub/rel.pdf")), absoluto)
            self.assertEqual(ingest._extrair(Path("sub") / "rel.pdf"), absoluto)
            os.chdir(volta)
        paginas, _ = leitor_isolado.rodar(SAIDA % "[os.getcwd()]", "")
        self.assertEqual(paginas, ["/"])


class TestIngerir(Base):
    def test_LI12_ingerir_usa_o_leitor_e_para_sem_gravar(self):
        """T-LI-12: `ingerir` reads through the child; with 1 good PDF and 1 that stops the reader it exits 2 with `erro: <file>: leitor parou (<reason>)` and writes 0 files"""
        import ingest, leitor_isolado
        self.poe("bom")
        with mock.patch.object(leitor_isolado, "ler", wraps=leitor_isolado.ler) as visto:
            rc, _, err = self.run_lab("ingerir")
        self.assertEqual(rc, 0, err)
        self.assertEqual(visto.call_count, 1)
        ruim = b"isto nao e um pdf\n" * 10
        (self.corpus / "ruim.pdf").write_bytes(ruim)
        with open(self.corpus / "ATRIBUICAO.md", "a", encoding="utf-8") as f:
            import hashlib
            f.write(f"| ruim | {hashlib.sha256(ruim).hexdigest()} | https://x.invalid/r.pdf | 2026-12-21 | CC-BY-4.0 | x | 1 |\n")
        import shutil
        shutil.rmtree(self.corpus / "texto")
        shutil.rmtree(self.ev)
        self.ev.mkdir()
        antes = self.arquivos()
        rc, _, err = self.run_lab("ingerir")
        self.assertEqual(rc, 2)
        self.assertIn("erro: ruim.pdf: leitor parou (pdf ilegível)", err)
        self.assertEqual(self.arquivos(), antes)


class TestImports(unittest.TestCase):
    def test_LI13_subprocess_so_nos_tres_modulos(self):
        """T-LI-13: T-13 accepts `subprocess` only in final_lat.py, leitor_isolado.py and sandbox_codigo.py: `subprocess` in operacao.py or in the other data agent modules is caught"""
        from tests.test_s1_ingestao import problemas_imports
        self.assertEqual(problemas_imports("leitor_isolado.py", "import subprocess\n"), [])
        self.assertEqual(problemas_imports("final_lat.py", "import subprocess\n"), [])
        self.assertEqual(problemas_imports("sandbox_codigo.py", "import subprocess\n"), [])
        for nome in ("operacao.py", "agente_dados.py", "modelos_agente.py", "comparar_modelos.py"):
            self.assertEqual(problemas_imports(nome, "import subprocess\n"), ["import subprocess"], nome)
        self.assertEqual(problemas_imports("leitor_isolado.py", "import httpx\n"), ["import httpx"])
        self.assertEqual(problemas_imports("x.py", "from subprocess import run\n"), ["import subprocess"])


if __name__ == "__main__":
    unittest.main()
