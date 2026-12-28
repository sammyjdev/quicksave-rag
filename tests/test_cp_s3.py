"""Public code: the API contract comes from the environment, a stale price stops at 4, `escolher-lat` commits with no co-author line."""
import contextlib, io, json, os, socket, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import lab  # noqa: E402

VARS = ("LAB_API_BASE", "LAB_API_KEY", "LAB_LLM_MODELO")
BOM = {"LAB_API_BASE": "https://api.exemplo.invalid/v1", "LAB_API_KEY": "chave-falsa-do-teste", "LAB_LLM_MODELO": "exemplo/llm-de-teste"}
# commands that always call the API: lab.py checks the 3 variables before anything else
PAGOS = [["indexar-api", "--modelo", "exemplo/emb", "--chunk", "pagina"],
         ["avaliar-r2", "--braco", "emb:exemplo/emb:vetor"], ["avaliar-r2", "--braco", "rr:exemplo/rr:10"],
         ["avaliar-r2", "--braco", "llm:exemplo/emb:hibrido"],
         ["lat-s2"], ["lat-s3"], ["lat-s4"], ["lat-s5"], ["avaliar-lat", "--braco", "rr:exemplo/rr:10:trecho"], ["final-lat"]]
COM_LLM = [["chunk-llm"], ["fumaca-api"]]
# lat-s1 measures the local stage first and final-r2 may need no API (base arm): they check inside, before the 1st call (T-CP-11)


def rodar(argv, env):
    """lab.main in a fresh base, with only `env` among the 3 variables; returns (rc, stderr, connections tried)."""
    tentativas = []

    def bloqueado(self, *a, **k):
        tentativas.append(a)
        raise OSError("rede cortada no teste")
    with tempfile.TemporaryDirectory() as d, \
            mock.patch.dict(os.environ, env, clear=False), \
            mock.patch.object(socket.socket, "connect", bloqueado), \
            mock.patch.object(socket, "create_connection", bloqueado):
        for v in VARS:
            if v not in env:
                os.environ.pop(v, None)
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            rc = lab.main(list(argv), base=d)
    return rc, err.getvalue(), tentativas


class TestAmbiente(unittest.TestCase):
    def test_CP05_AC21_sem_cada_variavel_sai_2_diz_qual_e_abre_0_conexoes(self):
        """T-CP-05: every API command without LAB_API_BASE or LAB_API_KEY exits 2, names the variable, opens 0 connections"""
        for argv in PAGOS + COM_LLM:
            for falta in ("LAB_API_BASE", "LAB_API_KEY"):
                env = {k: v for k, v in BOM.items() if k != falta}
                rc, err, t = rodar(argv, env)
                self.assertEqual((rc, t), (2, []), f"{argv} sem {falta}: {err}")
                self.assertIn(falta, err, argv)

    def test_CP06_AC21_llm_sem_modelo_sai_2(self):
        """T-CP-06: a command that uses the LLM, without `LAB_LLM_MODELO`, exits 2 and names it, 0 connections"""
        env = {k: v for k, v in BOM.items() if k != "LAB_LLM_MODELO"}
        for argv in COM_LLM:
            rc, err, t = rodar(argv, env)
            self.assertEqual((rc, t), (2, []), f"{argv}: {err}")
            self.assertIn("LAB_LLM_MODELO", err, argv)

    def test_CP07_AC21_base_sem_https_sai_2(self):
        """T-CP-07: LAB_API_BASE that does not start with https:// -> exit 2, names LAB_API_BASE, 0 connections"""
        for base in ("http://api.exemplo.invalid/v1", "api.exemplo.invalid", "ftp://x.invalid"):
            for argv in PAGOS + COM_LLM:
                rc, err, t = rodar(argv, dict(BOM, LAB_API_BASE=base))
                self.assertEqual((rc, t), (2, []), f"{argv} {base}: {err}")
                self.assertIn("LAB_API_BASE", err)
                self.assertIn("https://", err)

    def test_CP08_AC21_o_endereco_vem_de_lab_api_base(self):
        """T-CP-08: the client builds every URL from LAB_API_BASE; nothing else names a host"""
        import api_braco, gasto
        urls = []

        def sender(url, headers, body, timeout):
            urls.append(url)
            if url.endswith("/embeddings"):
                return 200, {"data": [{"embedding": [1.0]}], "usage": {"prompt_tokens": 5}}
            return 200, {"choices": [{"message": {"content": "[1]"}}], "usage": {"prompt_tokens": 5, "completion_tokens": 1}}
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, dict(BOM, LAB_API_BASE="https://outro.exemplo.invalid/v9/")):
            precos = Path(d) / "precos.json"
            precos.write_text(json.dumps({"modelos": {m: {"usd_1m_entrada": 0.01, "usd_1m_saida": 0.02, "fonte": "https://exemplo.invalid/precos",
                                                         "acessado_em": gasto.hoje_sp()} for m in ("exemplo/emb", "exemplo/llm-de-teste")}}), encoding="utf-8")
            g = gasto.Guarda(Path(d) / "gasto.jsonl", precos, "teste", "S3")
            cl = api_braco.Cliente.do_ambiente(g, {"srd-5.1": "CC-BY-4.0"}, ["q"], sender=sender, esperar=lambda s: None, saidas={"srd-5.1": "api"})
            cl.embeddings("exemplo/emb", [[api_braco.pagina("srd-5.1", "texto da pagina")]])
            cl.chat("exemplo/llm-de-teste", [api_braco.instrucao(api_braco.PROMPT_CHUNK), api_braco.pagina("srd-5.1", "1 x")], 5)
        self.assertEqual(urls, ["https://outro.exemplo.invalid/v9/openai/embeddings", "https://outro.exemplo.invalid/v9/openai/chat/completions"])
        self.assertFalse(hasattr(api_braco, "BASE"))


from tests.test_lat_s1 import BaseLat  # noqa: E402


class TestLatS1(BaseLat):
    def test_CP11_AC21_lat_s1_sem_variavel_ou_sem_https_sai_2_e_diz_qual(self):
        """T-CP-11: lat-s1 without LAB_API_BASE, without LAB_API_KEY or with an http:// base exits 2, names the variable, 0 calls"""
        for env, nome in (({"LAB_API_BASE": None}, "LAB_API_BASE"), ({"LAB_API_KEY": None}, "LAB_API_KEY"),
                          ({"LAB_API_BASE": "http://api.exemplo.invalid/v1"}, "LAB_API_BASE")):
            with mock.patch.dict(os.environ, {}):
                for k, v in env.items():
                    os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
                rc, out, err = self.run_lab("lat-s1")
            self.assertEqual(rc, 2, err)
            self.assertIn(nome, err)
            self.assertEqual(self.api_lat.chamadas, [])


class TestPrecoDoDia(BaseLat):
    def test_CP09_AC22_preco_sem_acessado_em_de_hoje_sai_4_sem_chamada(self):
        """T-CP-09: the 3 variables set, price file read on another day -> exit 4, `preço não lido hoje`, 0 calls (`lat-s1` and `indexar-api`)"""
        import gasto
        from tests.test_lat_s1 import precos_lat, E8
        from tests.test_r2_s1 import precos_fake
        from tests.test_r2_s3 import TODOS
        with self.assertRaises(gasto.GastoError) as c:
            gasto.Guarda(self.base / "g.jsonl", precos_lat(self.tool, acessado="2000-01-01"), "teste", "S1").precos.preco(E8)
        self.assertEqual(c.exception.codigo, 4)
        rc, out, err = self.run_lab("lat-s1")
        self.assertEqual(rc, 4, err)
        self.assertIn("preço não lido hoje", err)
        self.assertEqual(self.api_lat.chamadas, [])
        precos_fake(self.tool, acessado="2000-01-01", modelos=TODOS)
        rc, out, err = self.run_lab("indexar-api", "--modelo", "Qwen/Qwen3-Embedding-4B", "--chunk", "pagina")
        self.assertEqual(rc, 4, err)
        self.assertIn("preço não lido hoje", err)
        self.assertEqual(self.api.chamadas, [])


def git(d, *a):
    return subprocess.run(["git", "-C", str(d), *a], check=True, capture_output=True, text=True).stdout


class TestCommitSemCoautor(unittest.TestCase):
    def test_CP10_AC20_comitar_sem_linha_de_coautor_e_com_o_autor_do_git(self):
        """T-CP-10: final_lat._comitar writes 0 co-author lines and the author is the one of the user's git"""
        import final_lat
        with tempfile.TemporaryDirectory() as d:
            git(d, "init", "-q"); git(d, "config", "user.email", "t@t"); git(d, "config", "user.name", "t")
            (Path(d) / "escolha-lat.json").write_text("{}\n", encoding="utf-8")
            final_lat._comitar(Path(d), "escolha-lat.json", "escolha-lat: teste")
            msg = git(d, "log", "-1", "--format=%B")
            autor = git(d, "log", "-1", "--format=%an <%ae>|%cn <%ce>").strip()
        self.assertNotIn("co-authored-by", msg.lower())
        self.assertEqual(msg.strip(), "escolha-lat: teste")
        self.assertEqual(autor, "t <t@t>|t <t@t>")
        self.assertFalse(hasattr(final_lat, "TRAILER"))


if __name__ == "__main__":
    unittest.main()
