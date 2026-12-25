"""Public code package: one lab with both branches; `--base` means only the data root."""
import json, shutil, subprocess, sys, tempfile, textwrap, unittest
from pathlib import Path
from tests.test_mv_s1 import BaseMV, RAIZ, git, sha

REDE_DO_LAB = ("api_braco", "api_r2", "final_r2", "chunker", "rerank_r2", "http.client", "ssl")


class TestReproduzirSemRede(BaseMV):
    def rodar(self, argv, com_base_kw):
        saida = self.base / "saida"
        argv = [a.replace("{BASE}", str(self.base)).replace("{SAIDA}", str(saida)) for a in argv]
        kw = f", base={str(self.base)!r}" if com_base_kw else ""
        prog = textwrap.dedent(f"""
            import sys, io, contextlib
            sys.path.insert(0, {str(RAIZ)!r})
            import lab
            err = io.StringIO()
            with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                rc = lab.main({argv!r}{kw})
            print(sorted(m for m in {REDE_DO_LAB!r} if m in sys.modules))
            print(err.getvalue().replace(chr(10), " "))
        """)
        r = subprocess.run([sys.executable, "-I", "-c", prog], capture_output=True, text=True, timeout=120)
        mods, err = (r.stdout.split("\n") + ["", ""])[:2]
        return mods, err, r

    def test_CP01_AC5_base_antes_depois_ou_sem_base_nao_carrega_rede(self):
        """T-CP-01: `reproduzir-dev --saida <dir>` with --base before the command, after it, or without --base loads none of api_r2, api_braco, chunker, rerank_r2, final_r2"""
        casos = {
            "antes": (["--base", "{BASE}", "reproduzir-dev", "--saida", "{SAIDA}"], False),
            "depois": (["reproduzir-dev", "--saida", "{SAIDA}", "--base", "{BASE}"], False),
            "sem": (["reproduzir-dev", "--saida", "{SAIDA}"], True),
        }
        for nome, (argv, kw) in casos.items():
            mods, err, r = self.rodar(argv, kw)
            self.assertEqual(mods, "[]", f"{nome}: {r.stdout}{r.stderr}")
            self.assertNotIn("--base precisa", err, nome)
            self.assertNotIn("fora do checkout", err, nome)

    def test_CP02_AC5_outro_comando_ainda_carrega_rede(self):
        """T-CP-02: the check is real - a command other than reproduzir-dev, with --base, does load the lab network modules"""
        mods, err, r = self.rodar(["--base", "{BASE}", "conferir-registro"], False)
        self.assertNotEqual(mods, "[]", r.stdout + r.stderr)


class TestRegistroNaPastaDoLab(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory(); self.addCleanup(self._t.cleanup)
        t = Path(self._t.name)
        self.copia = t / "lab-copia"; self.copia.mkdir()
        for f in RAIZ.glob("*.py"):
            shutil.copy(f, self.copia / f.name)
        shutil.copy(RAIZ / "metas.json", self.copia / "metas.json")
        (self.copia / "requirements.txt").write_text("pypdf==5.1.0\nnumpy==2.5.5\n", encoding="utf-8")
        (self.copia / "indices").mkdir()
        (self.copia / "indices" / "pagina.json").write_text("p", encoding="utf-8")
        git(self.copia, "init", "-q"); git(self.copia, "config", "user.email", "t@t"); git(self.copia, "config", "user.name", "t")
        git(self.copia, "add", "-A"); git(self.copia, "commit", "-q", "-m", "base")
        self.raiz = t / "raiz"
        (self.raiz / "evidence" / "x").mkdir(parents=True)
        (self.raiz / "evidence" / "x" / "a.md").write_text("alfa\n", encoding="utf-8")
        (self.raiz / "tools" / "lab-rag").mkdir(parents=True)

    def test_CP03_AC6_base_na_linha_de_comando_grava_registro_na_pasta_do_lab(self):
        """T-CP-03: `lab.py --base <root> registrar ...` writes `registro.jsonl` next to that lab.py, and nothing under <root>/tools/lab-rag"""
        a = self.raiz / "evidence" / "x" / "a.md"
        argv = ["--base", str(self.raiz), "registrar", "--id", "t1", "--split", "dev", "--n", "83", "--braco", "b", "--hit5", "64/83",
                "--decisao", "recusada", "--papel", "builder", "--arquivo", f"evidence/x/a.md={sha(a)}"]
        r = subprocess.run([sys.executable, "-I", str(self.copia / "lab.py"), *argv], capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue((self.copia / "registro.jsonl").exists())
        self.assertEqual(json.loads((self.copia / "registro.jsonl").read_text(encoding="utf-8").splitlines()[0])["id"], "t1")
        self.assertEqual(list((self.raiz / "tools" / "lab-rag").iterdir()), [])


class TestRegistroComBaseDeTeste(BaseMV):
    def test_CP04_AC6_main_com_base_grava_em_base_tools_lab_rag(self):
        """T-CP-04: main(argv, base=tmp), as the tests use it, writes `registro.jsonl` only in <tmp>/tools/lab-rag"""
        self.assertEqual(self.registrar()[0], 0)
        achados = sorted(p.relative_to(self.base).as_posix() for p in self.base.rglob("registro.jsonl"))
        self.assertEqual(achados, ["tools/lab-rag/registro.jsonl"])


if __name__ == "__main__":
    unittest.main()
