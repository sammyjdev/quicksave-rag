"""Edge cases of the registry, the gate and the exit, with no network."""
import json, subprocess, sys, textwrap
from tests.test_mv_s1 import BaseMV, RAIZ

REDE_DO_LAB = ("api_braco", "api_r2", "final_r2", "chunker", "rerank_r2", "http.client", "ssl")


class TestSemRede(BaseMV):
    def test_MV79_AC13_reproduzir_dev_nao_carrega_modulo_de_rede_do_lab(self):
        """T-MV-79: a process that starts `lab.py reproduzir-dev` has none of api_braco, api_r2, final_r2, chunker, rerank_r2, http.client or ssl in sys.modules"""
        prog = textwrap.dedent(f"""
            import sys, io, contextlib
            sys.path.insert(0, {str(RAIZ)!r})
            import lab
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                rc = lab.main(["reproduzir-dev"], base={str(self.base)!r})  # sem --saida: sai 2 depois de importar o comando
            print(rc, sorted(m for m in {REDE_DO_LAB!r} if m in sys.modules), "falta --saida" in err.getvalue())
        """)
        r = subprocess.run([sys.executable, "-I", "-c", prog], capture_output=True, text=True, timeout=120)
        self.assertEqual(r.stdout.strip(), "2 [] True", r.stdout + r.stderr)

    def test_MV80_AC13_erro_de_api_ainda_sai_com_o_codigo_dele(self):
        """T-MV-80: ApiError from an API command still exits with its own code (the except no longer needs api_braco imported up front)"""
        import api_braco, api_r2, io, contextlib
        from unittest import mock
        import lab

        def boom(*a, **k):
            raise api_braco.ApiError("falha de teste")
        env = {"LAB_API_BASE": "https://api.exemplo.invalid/v1", "LAB_API_KEY": "chave-falsa-do-teste", "LAB_LLM_MODELO": "exemplo/llm-de-teste"}
        with mock.patch.object(api_r2, "fumaca", boom), mock.patch.dict(__import__("os").environ, env), contextlib.redirect_stderr(io.StringIO()):
            rc = lab.main(["fumaca-api"], base=self.base)
        self.assertEqual(rc, 5)


class TestRegistroBordas(BaseMV):
    def test_MV81_AC34_registro_vazio_falha_fechado_com_mensagem(self):
        """T-MV-81: an empty `registro.jsonl` makes `registrar` and `conferir-registro` exit 2 with a message, writing nothing"""
        self.reg.write_bytes(b"")
        rc, _, err = self.registrar()
        self.assertEqual(rc, 2); self.assertIn("vazio", err)
        self.assertEqual(self.reg.read_bytes(), b"")
        rc, _, err = self.run_lab("conferir-registro")
        self.assertEqual(rc, 2); self.assertIn("vazio", err)

    def test_MV82_AC34_sem_quebra_de_linha_final_falha_fechado(self):
        """T-MV-82: a `registro.jsonl` whose last line has no newline makes `registrar` exit 2 with a message and leaves the bytes untouched"""
        self.assertEqual(self.registrar()[0], 0)
        b = self.reg.read_bytes().rstrip(b"\n"); self.reg.write_bytes(b)
        rc, _, err = self.registrar("t2")
        self.assertEqual(rc, 2); self.assertIn("quebra de linha final", err)
        self.assertEqual(self.reg.read_bytes(), b)
        rc, _, err = self.run_lab("conferir-registro")
        self.assertEqual(rc, 2); self.assertIn("quebra de linha final", err)
