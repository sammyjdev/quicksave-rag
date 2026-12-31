"""Round 2: API smoke test, `indexar-api` with cache and `emb:<modelo>:vetor|hibrido` arms. Fake sender, no network."""
import hashlib, json, math, os
from unittest import mock
import busca, gasto, embed
from tests.test_r2_s1 import precos_fake
from tests.test_r2_s2 import BaseR2

KEY = "sk-TESTE0000"
Q3 = "Qwen/Qwen3-Embedding-0.6B"
TODOS = {"Qwen/Qwen3-Embedding-0.6B": (0.01, None), "Qwen/Qwen3-Embedding-4B": (0.02, None), "Qwen/Qwen3-Embedding-8B": (0.01, None),
         "BAAI/bge-m3": (0.01, None), "Qwen/Qwen3-Reranker-0.6B": (0.01, None), "Qwen/Qwen3-Reranker-4B": (0.025, None),
         "Qwen/Qwen3-Reranker-8B": (0.05, None), "exemplo/llm-de-teste": (0.02, 0.04)}
DIM = 1024


def vetor(t):
    v = [0.0] * DIM
    for w in busca.tokens(t):
        v[int(hashlib.md5(w.encode()).hexdigest(), 16) % DIM] += 1
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


class FakeApi:
    def __init__(self, status=200):
        self.chamadas, self.status = [], status
    def __call__(self, url, cab, corpo, timeout):
        c = json.loads(corpo)
        self.chamadas.append((url, cab, c))
        if self.status != 200:
            return self.status, {}
        if url.endswith("/openai/embeddings"):
            ins = c["input"]
            return 200, {"data": [{"embedding": vetor(t.split("Query: ")[-1] if t.startswith("Instruct:") else t)} for t in ins],
                         "usage": {"prompt_tokens": gasto.est_embed(ins)}}
        if "/inference/" in url:
            return 200, {"scores": [0.5] * len(c["documents"]), "input_tokens": 10}
        return 200, {"choices": [{"message": {"content": "[3]"}}], "usage": {"prompt_tokens": 50, "completion_tokens": 3}}
    def embeddings(self):
        return [x for x in self.chamadas if x[0].endswith("/openai/embeddings")]


class BaseS3(BaseR2):
    def setUp(self):
        super().setUp()
        import api_r2
        self.api_r2 = api_r2
        p = mock.patch.object(__import__("api_braco"), "API_PERMITIDOS", frozenset({"srd-a", "srd-b", "srd-c"})); p.start(); self.addCleanup(p.stop)
        self.tool = self.base / "tools" / "lab-rag"; self.tool.mkdir(parents=True, exist_ok=True)
        precos_fake(self.tool, modelos=TODOS)
        (self.corpus / "ATRIBUICAO.md").write_text("".join(
            f"| {d} | {hashlib.sha256(d.encode()).hexdigest()} | https://x | 2026-12-21 | CC-BY-4.0 | frase | 1 | api |\n" for d in ("srd-a", "srd-b", "srd-c")), encoding="utf-8")
        self.api = FakeApi()
        api_r2.SENDER = self.api
        api_r2.ESPERAR = lambda s: None
        self.addCleanup(lambda: (setattr(api_r2, "SENDER", None), setattr(api_r2, "RELOGIO", __import__("time").perf_counter)))
        for k, v in (("LAB_API_KEY", KEY), ("LAB_API_BASE", "https://api.exemplo.invalid/v1"), ("LAB_LLM_MODELO", "exemplo/llm-de-teste")):
            os.environ[k] = v
            self.addCleanup(os.environ.pop, k, None)
        embed.FACTORY = lambda m: __import__("tests.test_s4_vetor", fromlist=["FakeEmb"]).FakeEmb()
        self.addCleanup(lambda: setattr(embed, "FACTORY", None))
        self.r1(False); self.perguntas_r2(); self.gravar_sha_r2()
        self.assertEqual(self.run_lab("indexar", "--chunk", "pagina", "--busca", "hibrido")[0], 0)
        self.assertEqual(self.run_lab("avaliar-r2", "--braco", "base")[0], 0)  # needs the local vector index
    def livro(self):
        p = self.ev2 / "gasto.jsonl"
        return [json.loads(l) for l in p.read_text(encoding="utf-8").split("\n") if l] if p.exists() else []
    def tudo_no_dev(self):
        return " ".join((self.ev2 / f).read_text(encoding="utf-8") for f in os.listdir(self.ev2) if f.endswith((".md", ".json", ".jsonl", ".csv")))


class TestFumaca(BaseS3):


    def caso_T98_AC14_sem_chave_sai_2_sem_linha_no_livro(self):
        """T-98: without LAB_API_KEY the paid commands exit 2 and write no ledger line"""
        os.environ.pop("LAB_API_KEY")
        for a in (("fumaca-api",), ("indexar-api", "--modelo", Q3, "--chunk", "pagina"), ("avaliar-r2", "--braco", f"emb:{Q3}:vetor")):
            rc, out, err = self.run_lab(*a)
            self.assertEqual(rc, 2, a)
            self.assertIn("LAB_API_KEY", err)
        self.assertEqual(self.livro(), [])
        self.assertEqual(self.api.chamadas, [])


class TestIndexarApi(BaseS3):
    def n_pag(self):
        return len(busca.ler_indice(self.tool / "indices" / "pagina.json"))


    def caso_T100_AC15_modelo_fora_da_lista_chunk_llm_sem_indice_e_estimativa_acima_do_teto_sai_antes_de_chamar(self):
        """T-100: unknown model -> 2; --chunk llm without chunks-llm.jsonl -> 2; ledger near the dev limit -> 4 before the first call"""
        self.assertEqual(self.run_lab("indexar-api", "--modelo", "Qwen/Qwen3-Reranker-8B", "--chunk", "pagina")[0], 2)
        self.assertEqual(self.run_lab("indexar-api", "--modelo", Q3, "--chunk", "llm")[0], 2)
        (self.ev2).mkdir(exist_ok=True)
        (self.ev2 / "gasto.jsonl").write_text(json.dumps({"t": "x", "id": "c0001", "estado": "fechada", "comando": "x", "slice": "S3", "modelo": "m",
                                                           "tokens_est": 1, "usd_est": 0.59999, "tokens_api": 1, "usd_real": 0.59999}) + "\n", encoding="utf-8")
        rc, out, err = self.run_lab("indexar-api", "--modelo", "Qwen/Qwen3-Embedding-4B", "--chunk", "pagina")
        self.assertEqual(rc, 4)
        self.assertIn("teto de gasto", err)
        self.assertEqual(self.api.chamadas, [])


class TestBracoEmb(BaseS3):

    def caso_T102_AC16_sem_indexar_api_ou_split_final_ou_sha_velho_sai_2_sem_chamada(self):
        """T-102: arm without its cache -> 2 (run `indexar-api`); --split final -> 2; unknown arm -> 2; 0 calls"""
        self.assertEqual(self.run_lab("avaliar-r2", "--braco", f"emb:{Q3}:vetor")[0], 2)
        self.assertEqual(self.run_lab("avaliar-r2", "--braco", f"emb:{Q3}:vetor", "--split", "final")[0], 2)
        self.assertEqual(self.run_lab("avaliar-r2", "--braco", "emb:Modelo/Qualquer:vetor")[0], 2)
        self.assertEqual(self.run_lab("avaliar-r2", "--braco", f"emb:{Q3}:bm25")[0], 2)
        self.assertEqual(self.api.chamadas, [])

    def caso_T103_AC16_gasto_do_braco_vem_do_livro_e_a_trava_persiste_entre_execucoes(self):
        """T-103: the arm's US$ come from the ledger lines of its command; a ledger at 0.5999 spent stops the next arm with exit 4 and 0 calls"""
        self.assertEqual(self.run_lab("indexar-api", "--modelo", Q3, "--chunk", "pagina")[0], 0)
        with open(self.ev2 / "gasto.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": "x", "id": "c9999", "estado": "fechada", "comando": "outro", "slice": "S3", "modelo": "m", "tokens_est": 1,
                                "usd_est": 0.6, "tokens_api": 1, "usd_real": 0.6}) + "\n")
        n = len(self.api.chamadas)
        rc, out, err = self.run_lab("avaliar-r2", "--braco", f"emb:{Q3}:vetor")
        self.assertEqual(rc, 4)
        self.assertEqual(len(self.api.chamadas), n)
        self.assertFalse((self.ev2 / "s3-r2-embed.md").exists())


if __name__ == "__main__":
    import unittest
    unittest.main()
