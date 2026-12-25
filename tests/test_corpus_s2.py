"""Local corpus: `--base` and refusal outside the main checkout. No network."""
import io, contextlib, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
import lab

RAIZ = Path(__file__).resolve().parent.parent


def rodar(argv, **kw):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = lab.main(list(argv), **kw)
    return rc, out.getvalue(), err.getvalue()


def arquivos(p):
    return sorted((str(x.relative_to(p)), x.stat().st_mtime_ns) for x in Path(p).rglob("*") if x.is_file())


class TestBase(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory(); self.addCleanup(self._t.cleanup)
        self.base = Path(self._t.name) / "base"
        (self.base / "corpus-rpg").mkdir(parents=True)
        (self.base / "evidence" / "lab-rag").mkdir(parents=True)
        (self.base / "tools" / "lab-rag").mkdir(parents=True)

    def test_C08_AC7_base_usa_as_3_pastas_da_base(self):
        """C-07: WHERE `--base <pasta>` THEN `ingerir` reads `<pasta>/corpus-rpg` (here empty -> `nenhum PDF`, exit 2 from that folder, not from Shared)"""
        with mock.patch("ingest.ingerir") as ing:
            rc, out, err = rodar(["ingerir", "--base", str(self.base)])
        self.assertEqual(rc, 0, err)
        self.assertEqual(ing.call_args[0], (self.base / "corpus-rpg", self.base / "evidence" / "lab-rag"))
        with mock.patch("avaliacao.indexar", return_value=0) as ix:
            self.assertEqual(rodar(["indexar", "--chunk", "pagina", "--busca", "vetor", "--base", str(self.base)])[0], 0)
        self.assertEqual(ix.call_args[0][:2], (self.base / "corpus-rpg", self.base / "tools" / "lab-rag"))

    def test_C09_AC7_base_sem_valor_ou_pasta_inexistente_sai_2_sem_ler_nada(self):
        """C-07: `--base` with no value or a missing folder -> exit 2 before reading any file"""
        antes = arquivos(self.base)
        for argv in (["ingerir", "--base"], ["ingerir", "--base", str(self.base / "nao-existe")]):
            with self.subTest(argv=argv), mock.patch("builtins.open", side_effect=AssertionError("leu arquivo")):
                rc, out, err = rodar(argv)
                self.assertEqual(rc, 2)
                self.assertIn("--base", err)
        self.assertEqual(arquivos(self.base), antes)

    def test_C10_AC8_sem_base_fora_do_checkout_principal_sai_2_sem_tocar_arquivo(self):
        """C-08: without --base from a folder that is not DEFAULT_BASE/tools/lab-rag -> exit 2 `fora do checkout principal: use --base <pasta>`, 0 files changed"""
        pasta = Path(self._t.name) / "a" / "b" / "c" / "wt"; pasta.mkdir(parents=True)
        shutil.copy(RAIZ / "lab.py", pasta / "lab.py")
        antes = arquivos(self._t.name)
        r = subprocess.run([sys.executable, "-I", "-B", str(pasta / "lab.py"), "ingerir"], capture_output=True, text=True, env={"PATH": os.environ.get("PATH", "")})
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("fora do checkout principal: use --base <pasta>", r.stderr)
        self.assertEqual(arquivos(self._t.name), antes)

    def test_C11_AC8_do_checkout_principal_o_padrao_segue_shared(self):
        """C-08: from the main checkout (tools/lab-rag) the default base stays DEFAULT_BASE"""
        self.assertEqual(lab.PRINCIPAL, lab.DEFAULT_BASE / "tools" / "lab-rag")
        with mock.patch.object(lab, "PASTA", lab.PRINCIPAL), mock.patch("ingest.ingerir") as ing:
            rc, _, _ = rodar(["ingerir"])
        self.assertEqual(rc, 0)
        self.assertEqual(ing.call_args[0][0], lab.DEFAULT_BASE / "corpus-rpg")
