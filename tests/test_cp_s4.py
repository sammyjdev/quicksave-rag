"""Public code package: with `--base` pointing at an empty folder, a command stops with a message and exit code 2, never a Python error."""
import io, os, re, subprocess, sys, tempfile, unittest
from contextlib import redirect_stderr
from unittest import mock
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent

COMANDOS = (["amostra"], ["conferir-perguntas"], ["amostra-revisor"], ["sortear-r2"], ["lat-s1"], ["ganho"], ["ganho", "a", "b"],
            ["ganho", "a", "b", "--split", "dev"], ["estimar", "--slice", "S3"])


class TestBaseVazia(unittest.TestCase):
    def test_CP12_base_vazia_sai_2_com_aviso_sem_traceback(self):
        """T-CP-12: each of the 9 calls with `--base <empty folder>`, no key and no data -> exit 2, stderr starts with `erro:`, 0 `Traceback`, the folder stays empty"""
        env = {"PATH": os.environ.get("PATH", ""), "HOME": os.environ.get("HOME", ""), "LANG": "C.UTF-8"}
        for argv in COMANDOS:
            with self.subTest(cmd=argv[0]), tempfile.TemporaryDirectory() as d:
                vazia = Path(d) / "vazia"
                vazia.mkdir()
                r = subprocess.run([sys.executable, "-I", str(RAIZ / "lab.py"), *argv, "--base", str(vazia)],
                                   capture_output=True, text=True, timeout=300, env=env, cwd=d)
                self.assertNotIn("Traceback", r.stderr)
                self.assertEqual(r.returncode, 2, r.stderr)
                self.assertTrue(r.stderr.startswith("erro:"), r.stderr)
                self.assertEqual(list(vazia.iterdir()), [])


    def test_CP13_uso_lista_todos_os_comandos(self):
        """T-CP-13: an unknown command prints a usage line that names every command `lab.py` dispatches"""
        fonte = (RAIZ / "lab.py").read_text(encoding="utf-8")
        cmds = set(re.findall(r'cmd == "([\w-]+)"', fonte))
        for grupo in re.findall(r"elif cmd in \(([^)]*)\)", fonte):
            cmds |= set(re.findall(r'"([\w-]+)"', grupo))
        env = {"PATH": os.environ.get("PATH", ""), "HOME": os.environ.get("HOME", ""), "LANG": "C.UTF-8"}
        with tempfile.TemporaryDirectory() as d:
            r = subprocess.run([sys.executable, "-I", str(RAIZ / "lab.py"), "nada", "--base", d],
                               capture_output=True, text=True, timeout=300, env=env, cwd=d)
        self.assertEqual(r.returncode, 2, r.stderr)
        uso = set(r.stderr.strip().split(" ", 2)[-1].split("|"))
        self.assertTrue(len(cmds) > 20, cmds)
        self.assertEqual(sorted(cmds - uso), [])

    def test_CP14_arquivo_ausente_sem_nome_nao_diz_none(self):
        """T-CP-14: a missing-file error that carries no file name -> exit 2, `erro:` first, and no `falta None`"""
        sys.path.insert(0, str(RAIZ))
        try:
            import lab, avaliacao
            with tempfile.TemporaryDirectory() as d, mock.patch.object(avaliacao, "ganho", side_effect=FileNotFoundError("sem nome")):
                err = io.StringIO()
                with redirect_stderr(err):
                    rc = lab.main(["ganho", "a", "b", "--base", d])
        finally:
            sys.path.remove(str(RAIZ))
        self.assertEqual(rc, 2, err.getvalue())
        self.assertTrue(err.getvalue().startswith("erro:"), err.getvalue())
        self.assertNotIn("None", err.getvalue())


if __name__ == "__main__":
    unittest.main()
