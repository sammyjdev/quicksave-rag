"""Round 2: API smoke test, `indexar-api` with cache and `emb:<modelo>:vetor|hibrido` arms. Fake sender, no network."""
import hashlib, json, math, os, shutil
from unittest import mock
from pathlib import Path
import numpy as np
import api_braco, busca, gasto, embed, metas_r2
from tests.test_r2_s1 import precos_fake, HOJE
from tests.test_r2_s2 import BaseR2

KEY = "sk-TESTE0000"
Q3 = "Qwen/Qwen3-Embedding-0.6B"
BGE = "BAAI/bge-m3"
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
    def test_T96_AC14_uma_chamada_por_modelo_e_20_consultas_e_relatorio(self):
        """T-96: `fumaca-api`: 1 call per model (embedder, reranker, chat) + 20 Qwen3-0.6B queries; s3-r2-fumaca.md with vector size, p50, p95, tokens vs estimate, real US$"""
        rc, out, err = self.run_lab("fumaca-api")
        self.assertEqual(rc, 0, err)
        self.assertEqual(len(self.api.chamadas), 8 + 20)
        urls = [c[0] for c in self.api.chamadas]
        self.assertEqual(sum("/inference/" in u for u in urls), 3)
        self.assertEqual(sum(u.endswith("/chat/completions") for u in urls), 1)
        q = [c for c in self.api.embeddings() if c[2]["model"] == Q3][-20:]
        self.assertTrue(all(c[2]["input"][0].startswith("Instruct: Given a question about tabletop RPG rules") for c in q))
        t = (self.ev2 / "s3-r2-fumaca.md").read_text(encoding="utf-8")
        for trecho in ("1024", "p50", "p95", "tokens da API", "estimativa", "US$ real", Q3, "Qwen/Qwen3-Reranker-8B"):
            self.assertIn(trecho, t)
        self.assertNotIn("round trip acima de 0,5 s", t)
        self.assertTrue(t.rstrip().endswith("veredito: humano"))
        self.assertTrue(all(l["slice"] == "S3" and l["comando"] == "fumaca-api" for l in self.livro()))
        self.assertNotIn(KEY, self.tudo_no_dev())

    def test_T97_AC14_p95_acima_de_0_5_s_nao_bloqueia_e_marca_p95_fora_da_meta(self):
        """T-97: p95 > 0.5 s -> report says `round trip acima de 0,5 s` but `indexar-api` and the emb arms RUN; the arm table marks `p95 fora da meta`"""
        ticks = iter(i * 0.7 for i in range(100000))
        self.api_r2.RELOGIO = lambda: next(ticks)
        self.assertEqual(self.run_lab("fumaca-api")[0], 0)
        self.assertIn("round trip acima de 0,5 s", (self.ev2 / "s3-r2-fumaca.md").read_text(encoding="utf-8"))
        n = len(self.api.chamadas)
        self.assertEqual(self.run_lab("indexar-api", "--modelo", Q3, "--chunk", "pagina")[0], 0)
        self.assertGreater(len(self.api.chamadas), n)
        rc, out, err = self.run_lab("avaliar-r2", "--braco", f"emb:{Q3}:vetor")
        self.assertEqual(rc, 0, err)
        self.assertNotIn("p95 fora da meta", (self.ev2 / "s3-r2-embed.md").read_text(encoding="utf-8"))  # the fake's local p95 is low
        f = self.ev2 / "dev-r2.json"
        d = json.loads(f.read_text(encoding="utf-8"))
        for r in d[f"emb:{Q3}:vetor"]["perguntas"]:
            r["t"] = 0.9
        f.write_text(json.dumps(d), encoding="utf-8")
        import rodada2
        self.assertIn("p95 fora da meta", rodada2.relatorio_arms("t", "emb:", self.ev2))

    def test_T98_AC14_sem_chave_sai_2_sem_linha_no_livro(self):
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

    def test_T99_AC15_cache_por_modelo_e_sha_do_texto_segunda_corrida_0_chamadas(self):
        """T-99: 2nd run = 0 calls, 0 new ledger lines; other model = new calls; texts sent raw (no instruction); batches"""
        # with the `pagina` filter "curta" never enters the index: two equal pages of 20+ characters prove the deduplication
        with open(self.corpus / "texto" / "srd-a.jsonl", "a", encoding="utf-8") as f:
            for p in (9001, 9002):
                f.write(json.dumps({"doc": "srd-a", "pagina": p, "texto": "pagina repetida sem espaco extra"}) + "\n")
        self.assertEqual(self.run_lab("indexar", "--chunk", "pagina", "--busca", "hibrido")[0], 0)
        textos = [c["texto"] for c in busca.ler_indice(self.tool / "indices" / "pagina.json")]
        self.assertTrue(all(len(t.replace(" ", "")) >= 20 for t in textos))
        self.assertGreater(len(textos), len(set(textos)))
        rc, out, err = self.run_lab("indexar-api", "--modelo", Q3, "--chunk", "pagina")
        self.assertEqual(rc, 0, err)
        self.assertIn("estimativa", out)
        n1, linhas = len(self.api.embeddings()), len(self.livro())
        self.assertGreater(n1, 1)  # in batches
        self.assertLess(n1, len(self.api.embeddings()) * 17)
        enviados = [t for c in self.api.embeddings() for t in c[2]["input"]]
        unicos = {c["texto"] for c in busca.ler_indice(self.tool / "indices" / "pagina.json") if c["texto"].strip()}
        self.assertEqual(sorted(enviados), sorted(unicos))  # equal pages (`pagina repetida...`) are sent only once
        self.assertFalse(any(t.startswith("Instruct:") for t in enviados))
        cache = self.tool / "indices" / "cache-emb"
        self.assertTrue(cache.exists())
        rc, out, err = self.run_lab("indexar-api", "--modelo", Q3, "--chunk", "pagina")
        self.assertEqual(rc, 0, err)
        self.assertEqual(len(self.api.embeddings()), n1)
        self.assertEqual(len(self.livro()), linhas)
        self.assertEqual(self.run_lab("indexar-api", "--modelo", BGE, "--chunk", "pagina")[0], 0)
        self.assertEqual(len(self.api.embeddings()), 2 * n1)

    def test_T100_AC15_modelo_fora_da_lista_chunk_llm_sem_indice_e_estimativa_acima_do_teto_sai_antes_de_chamar(self):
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
    def test_T101_AC16_braco_vetor_e_hibrido_com_relatorio_ganho_e_custo(self):
        """T-101: emb arm writes s3-r2-embed.md (n, hit@5 Wilson, MRR, en/pt, p50, p95, RSS, US$ est/real, US$ per question, paired gain over base); questions are never cached; Qwen3 questions carry the instruction, bge-m3 does not"""
        for m in (Q3, BGE):
            self.assertEqual(self.run_lab("indexar-api", "--modelo", m, "--chunk", "pagina")[0], 0)
        antes = len(self.api.embeddings())
        rc, out, err = self.run_lab("avaliar-r2", "--braco", f"emb:{Q3}:hibrido")
        self.assertEqual(rc, 0, err)
        self.assertIn("estimativa", out)
        self.assertEqual(self.run_lab("avaliar-r2", "--braco", f"emb:{BGE}:vetor")[0], 0)
        novas = self.api.embeddings()[antes:]
        self.assertEqual(len(novas), 2 * 85)  # 83 + 2 warm-up per arm, one query per call
        q3 = [c for c in novas if c[2]["model"] == Q3]
        self.assertTrue(all(c[2]["input"][0].startswith("Instruct: Given a question") for c in q3))
        bg = [c for c in novas if c[2]["model"] == BGE]
        self.assertFalse(any(c[2]["input"][0].startswith("Instruct:") for c in bg))
        t = (self.ev2 / "s3-r2-embed.md").read_text(encoding="utf-8")
        for trecho in (f"emb:{Q3}:hibrido", f"emb:{BGE}:vetor", "n=83", "hit@5", "IC 95% Wilson", "MRR@10", "p50", "p95", "RSS", "US$ estimado", "US$ real",
                       "US$ por pergunta", "ganho sobre `base`", "10 000", "| en |", "| pt |", "2 de aquecimento"):
            self.assertIn(trecho, t)
        self.assertTrue(t.rstrip().endswith("veredito: humano"))
        d = json.loads((self.ev2 / "dev-r2.json").read_text(encoding="utf-8"))
        a = d[f"emb:{Q3}:hibrido"]
        self.assertEqual(len(a["perguntas"]), 83)
        self.assertEqual(sum(r["hit"] for r in a["perguntas"]), 83)  # question = anchor; RRF with BM25
        self.assertGreater(a["usd_real"], 0)
        self.assertGreaterEqual(sum(r["hit"] for r in d[f"emb:{BGE}:vetor"]["perguntas"]), 75)
        self.assertTrue(all(l["slice"] == "S3" for l in self.livro()))

    def test_T102_AC16_sem_indexar_api_ou_split_final_ou_sha_velho_sai_2_sem_chamada(self):
        """T-102: arm without its cache -> 2 (run `indexar-api`); --split final -> 2; unknown arm -> 2; 0 calls"""
        self.assertEqual(self.run_lab("avaliar-r2", "--braco", f"emb:{Q3}:vetor")[0], 2)
        self.assertEqual(self.run_lab("avaliar-r2", "--braco", f"emb:{Q3}:vetor", "--split", "final")[0], 2)
        self.assertEqual(self.run_lab("avaliar-r2", "--braco", "emb:Modelo/Qualquer:vetor")[0], 2)
        self.assertEqual(self.run_lab("avaliar-r2", "--braco", f"emb:{Q3}:bm25")[0], 2)
        self.assertEqual(self.api.chamadas, [])

    def test_T103_AC16_gasto_do_braco_vem_do_livro_e_a_trava_persiste_entre_execucoes(self):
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
