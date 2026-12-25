"""Local corpus: per-document barrier. Fake sender, fake key, no network."""
import hashlib, json, os, socket, tempfile
from pathlib import Path
from unittest import mock
import api_braco, ingest
from tests.test_r2_s1 import Base, FakeSender
from tests.test_r2_s3 import BaseS3, KEY

RAIZ = Path(__file__).resolve().parent.parent
HEX = lambda s: hashlib.sha256(s.encode()).hexdigest()
L7 = "| {d} | {h} | https://x | 2026-12-23 | CC-BY-4.0 | frase | 1 |"


def linha(doc, saida=None, licenca="CC-BY-4.0"):
    c = f"| {doc} | {HEX(doc)} | https://x | 2026-12-23 | {licenca} | frase | 1 |"
    return c if saida is None else c + f" {saida} |"


def atribuicao(tmp, *linhas):
    p = Path(tmp) / "ATRIBUICAO.md"
    p.write_text("\n".join(linhas) + "\n", encoding="utf-8")
    return p


class TestSaidaNaLinha(Base):
    def lido(self, *linhas):
        return ingest.ler_atribuicao(atribuicao(self.d, *linhas))

    def test_C01_AC1_saida_so_api_exato_e_7_colunas_vale_local(self):
        """C-01: WHEN `ler_atribuicao` reads 8 columns THEN `saida` = `api` only if the 8th cell is exactly `api`; 7 columns -> local; 9 columns ignored"""
        r = self.lido(linha("srd-5.1"))
        self.assertEqual(r[HEX("srd-5.1")]["saida"], "local")
        self.assertEqual(r[HEX("srd-5.1")]["doc"], "srd-5.1")
        self.assertEqual(self.lido(linha("srd-5.1", "api"))[HEX("srd-5.1")]["saida"], "api")
        self.assertEqual(self.lido(linha("srd-5.1", "API"))[HEX("srd-5.1")]["saida"], "local")
        self.assertEqual(self.lido(linha("srd-5.1", "sim"))[HEX("srd-5.1")]["saida"], "local")
        self.assertEqual(self.lido(linha("srd-5.1", "api") + " x |"), {})


def cliente(sender, tmp, licencas, saidas, classe=api_braco.Cliente, **kw):
    from tests.test_r2_s1 import precos_fake
    import gasto
    from tests.test_r2_s1 import HOJE
    precos = precos_fake(Path(tmp))
    guarda = gasto.Guarda(Path(tmp) / "gasto.jsonl", precos, comando="t", slice="S1", dev=True, hoje=HOJE)
    return classe("chave-falsa-teste", guarda=guarda, licencas=licencas, perguntas={"Qual é a CA?"}, sender=sender, esperar=lambda s: None, saidas=saidas, **kw)


def chamar(c, metodo, doc, texto="texto da pagina"):
    p = [api_braco.pagina(doc, texto)]
    q = [api_braco.pergunta("Qual é a CA?")]
    if metodo == "embeddings":
        return c.embeddings("Qwen/Qwen3-Embedding-0.6B", [p])
    if metodo == "rerank":
        return c.rerank("Qwen/Qwen3-Reranker-8B", q, [p])
    if metodo == "rerank_lat":
        return c.rerank_lat("Qwen/Qwen3-Reranker-8B", q, [p])
    return c.chat("exemplo/llm-de-teste", [api_braco.instrucao(api_braco.PROMPT_CHUNK)] + p, 50)


METODOS = ("embeddings", "rerank", "rerank_lat", "chat")
metodos_de = lambda classe: [m for m in METODOS if m != "rerank_lat" or classe is api_braco.ClienteLat]
RESP = {"embeddings": (200, {"data": [{"embedding": [1.0]}], "usage": {"prompt_tokens": 5}}),
        "rerank": (200, {"scores": [0.5], "input_tokens": 5}),
        "rerank_lat": (200, {"scores": [0.5], "input_tokens": 5}),
        "chat": (200, {"choices": [{"message": {"content": "[1]"}}], "usage": {"prompt_tokens": 5, "completion_tokens": 1}})}


class TestBarreira(Base):
    def test_C02_AC2_lista_fixada_e_tres_condicoes(self):
        """C-02: `API_PERMITIDOS` is pinned and README names the 3 conditions"""
        self.assertEqual(api_braco.API_PERMITIDOS, frozenset({"srd-5.1", "srd-5.2.1"}))
        self.assertIsInstance(api_braco.API_PERMITIDOS, frozenset)
        t = (RAIZ / "README.md").read_text(encoding="utf-8")
        for trecho in ("CC-BY-4.0", "`api`", "API_PERMITIDOS"):
            self.assertIn(trecho, t)

    def test_C03_AC2_so_passa_com_licenca_api_e_lista(self):
        """C-02: srd-5.1 CC-BY-4.0 `api` passes; 7 columns, doc-local `api` (out of list) and doc-local `local` exit 2"""
        casos = [("srd-5.1", "CC-BY-4.0", "api", True), ("srd-5.1", "CC-BY-4.0", "local", False), ("srd-5.1", "CC-BY-4.0", None, False),
                 ("doc-local", "CC-BY-4.0", "api", False), ("doc-local", "CC-BY-4.0", "local", False), ("srd-5.1", "outra", "api", False)]
        for doc, lic, saida, passa in casos:
            with self.subTest(doc=doc, lic=lic, saida=saida):
                s = FakeSender([RESP["embeddings"]])
                saidas = {} if saida is None else {doc: saida}
                c = cliente(s, self.d, {doc: lic}, saidas)
                if passa:
                    self.assertEqual(chamar(c, "embeddings", doc), [[1.0]])
                    self.assertEqual(len(s.chamadas), 1)
                else:
                    with self.assertRaises(api_braco.ApiError) as e:
                        chamar(c, "embeddings", doc)
                    self.assertEqual(e.exception.codigo, 2)
                    self.assertEqual(s.chamadas, [])

    def test_C04_AC3_cada_metodo_sai_2_sem_chamada_e_sem_livro(self):
        """C-03: doc-local page with `local` line -> ApiError 2 `texto de outra origem; nada foi enviado`, sender 0 calls, no `gasto.jsonl`"""
        for classe in (api_braco.Cliente, api_braco.ClienteLat):
            for m in metodos_de(classe):
                with self.subTest(classe=classe.__name__, metodo=m):
                    s = FakeSender([])
                    c = cliente(s, self.d, {"doc-local": "CC-BY-4.0"}, {"doc-local": "local"}, classe)
                    with self.assertRaises(api_braco.ApiError) as e:
                        chamar(c, m, "doc-local")
                    self.assertEqual(e.exception.codigo, 2)
                    self.assertIn("texto de outra origem; nada foi enviado", str(e.exception))
                    self.assertEqual(s.chamadas, [])
                    self.assertFalse((self.d / "gasto.jsonl").exists())

    def test_C05_AC4_atribuicao_com_srd_api_e_doc_local_nos_4_metodos(self):
        """C-04: ATRIBUICAO with 2 SRD lines `api` + a non-API document `local`: its page 0 calls, SRD page exactly 1 call, no key in env, socket.connect raises"""
        att = atribuicao(self.d, linha("srd-5.1", "api"), linha("srd-5.2.1", "api"), linha("doc-local", "local"))
        entradas = ingest.ler_atribuicao(att).values()
        licencas = {e["doc"]: e["licenca"] for e in entradas}
        saidas = {e["doc"]: e["saida"] for e in entradas}
        def bloqueado(*a, **k):
            raise OSError("sem rede")
        with mock.patch.dict(os.environ, {}, clear=False), mock.patch.object(socket.socket, "connect", bloqueado):
            os.environ.pop("LAB_API_KEY", None)
            for classe in (api_braco.Cliente, api_braco.ClienteLat):
                for m in metodos_de(classe):
                    with self.subTest(classe=classe.__name__, metodo=m):
                        s = FakeSender([RESP[m]])
                        c = cliente(s, self.d, licencas, saidas, classe)
                        with self.assertRaises(api_braco.ApiError):
                            chamar(c, m, "doc-local")
                        self.assertEqual(len(s.chamadas), 0)
                        chamar(c, m, "srd-5.1")
                        self.assertEqual(len(s.chamadas), 1)


class TestSaidasDoLab(BaseS3):
    """`chunk-llm` and `indexar-api` on a base with SRD (`api`) and a non-API document (`local`)."""

    def setUp(self):
        super().setUp()
        self.local_texto = "texto-exclusivo-do-doc-local-xyzzy " * 20
        with open(self.corpus / "texto" / "doc-local.jsonl", "w", encoding="utf-8") as f:
            for p in range(1, 6):
                f.write(json.dumps({"doc": "doc-local", "pagina": p, "texto": f"{self.local_texto} pagina {p}"}) + "\n")
        with open(self.corpus / "ATRIBUICAO.md", "a", encoding="utf-8") as f:
            f.write(linha("doc-local", "local") + "\n")
        self.assertEqual(self.run_lab("indexar", "--chunk", "pagina", "--busca", "hibrido")[0], 0)
        self.api.chamadas.clear()

    def corpos(self):
        return json.dumps([c[2] for c in self.api.chamadas])

    def test_C06_AC5_indexar_api_e_chunk_llm_saem_2_sem_texto_do_doc_local(self):
        """C-05: `indexar-api` and `chunk-llm` exit 2 and no request body holds text of the non-API document"""
        rc, out, err = self.run_lab("indexar-api", "--modelo", "Qwen/Qwen3-Embedding-0.6B", "--chunk", "pagina")
        self.assertEqual(rc, 2, err)
        self.assertNotIn("xyzzy", self.corpos())
        rc, out, err = self.run_lab("chunk-llm")
        self.assertEqual(rc, 2, err)
        self.assertNotIn("xyzzy", self.corpos())

    def test_C07_AC6_paginas_srd_so_de_docs_que_passam(self):
        """C-06: `rodada_lat.abrir_cliente` builds `paginas_srd` only from docs that pass the barrier (srd-* `api` yes, doc-local `local` no)"""
        import types, rodada_lat
        c = types.SimpleNamespace(corpus=self.corpus, ev1=self.ev, ev2=self.ev2, guarda=None)
        rodada_lat.abrir_cliente(c)
        docs = {d for d, _ in c.paginas_srd}
        self.assertEqual(docs, {"srd-a", "srd-b", "srd-c"})
        self.assertEqual(c.cl.saidas["doc-local"], "local")
