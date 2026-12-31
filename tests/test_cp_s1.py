"""Public code package: one lab with both branches; `--base` means only the data root."""
import subprocess, sys, textwrap, unittest
from tests.test_mv_s1 import BaseMV, RAIZ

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

    def caso_CP01_AC5_base_antes_depois_ou_sem_base_nao_carrega_rede(self):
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

    def caso_CP02_AC5_outro_comando_ainda_carrega_rede(self):
        """T-CP-02: the check is real - a command other than reproduzir-dev, with --base, does load the lab network modules"""
        mods, err, r = self.rodar(["--base", "{BASE}", "conferir-registro"], False)
        self.assertNotEqual(mods, "[]", r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
