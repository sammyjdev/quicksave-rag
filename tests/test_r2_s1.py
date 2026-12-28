"""Round 2: spend guard, API client and RAM gauge. Fake sender, no network."""
import ast, hashlib, json, os, tempfile, unittest
from unittest import mock
from pathlib import Path
import metas_r2, gasto, api_braco, ram, estimar

RAIZ = Path(__file__).resolve().parent.parent
HOJE = "2026-12-21"
KEY = "sk-TESTE0000"


def precos_fake(d, acessado=HOJE, modelos=None):
    p = Path(d) / "precos-r2.json"
    modelos = modelos or {"Qwen/Qwen3-Embedding-0.6B": (0.01, None), "Qwen/Qwen3-Reranker-8B": (0.05, None),
                          "exemplo/llm-de-teste": (0.02, 0.04)}
    p.write_text(json.dumps({"modelos": {m: {"usd_1m_entrada": e, "usd_1m_saida": s, "fonte": "https://x", "acessado_em": acessado}
                                         for m, (e, s) in modelos.items()}}), encoding="utf-8")
    return p


def livro_com(d, linhas):
    p = Path(d) / "gasto.jsonl"
    p.write_text("".join(json.dumps(l) + "\n" for l in linhas), encoding="utf-8")
    return p


def fechada(usd, i="c1"):
    return {"t": "2026-12-21T10:00:00Z", "id": i, "estado": "fechada", "comando": "x", "slice": "S3", "modelo": "m",
            "tokens_est": 1, "usd_est": usd, "tokens_api": 1, "usd_real": usd}


class Base(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory(); self.addCleanup(self._t.cleanup)
        self.d = Path(self._t.name)
        self.precos = precos_fake(self.d)
        self.livro = self.d / "gasto.jsonl"
        p = mock.patch.dict(os.environ, {"LAB_API_BASE": "https://api.exemplo.invalid/v1", "LAB_API_KEY": KEY}); p.start(); self.addCleanup(p.stop)

    def guarda(self, comando="avaliar-r2", dev=True, hoje=HOJE):
        return gasto.Guarda(self.livro, self.precos, comando=comando, slice="S3", dev=dev, hoje=hoje)


class TestMetas(unittest.TestCase):
    def test_T61_AC1_metas_r2_valores_e_so_dali(self):
        """T-61: `metas_r2.py` holds the 7 constants and `gasto.py` reads limits only from it"""
        self.assertEqual((metas_r2.HIT5, metas_r2.P95_S, metas_r2.RAM_GIB, metas_r2.PT_HIT5), (0.70, 0.5, 1.5, 0.50))
        self.assertEqual((metas_r2.GASTO_PARADA_USD, metas_r2.GASTO_DEV_USD, metas_r2.TETO_USD), (0.80, 0.60, 1.00))
        src = (RAIZ / "gasto.py").read_text(encoding="utf-8")
        self.assertIn("metas_r2", src)
        for lit in ("0.80", "0.8,", "0.60", "0.6,", "= 1.0"):
            self.assertNotIn(lit, src)


class TestEstimativa(Base):
    def test_T62_AC2_formulas_de_estimativa(self):
        """T-62: embedding ceil(chars/3)+16; rerank ceil(chars/3)+32 per pair; chat ceil(prompt/3) in + max_tokens out"""
        self.assertEqual(gasto.est_embed(["a" * 30, "b" * 31]), (10 + 16) + (11 + 16))
        self.assertEqual(gasto.est_rerank([("p" * 60, "q" * 20, "i" * 19)]), 33 + 32)
        self.assertEqual(gasto.est_chat("x" * 100, 200), (34, 200))

    def test_T63_AC2_recusa_acima_da_parada_no_final_e_do_dev_no_dev(self):
        """T-63: spent 0.7990 + est 0.0013 final-r2 -> exit 4, nothing sent; spent 0.5995 dev -> exit 4; spent 0.10 -> call made"""
        casos = [(0.7990, "final-r2", False, True), (0.5995, "avaliar-r2", True, True), (0.10, "avaliar-r2", True, False)]
        for gasto_atual, cmd, dev, recusa in casos:
            livro_com(self.d, [fechada(gasto_atual)])
            enviados = []
            g = self.guarda(cmd, dev)
            if recusa:
                with self.assertRaises(gasto.GastoError) as c:
                    g.reservar("Qwen/Qwen3-Reranker-8B", 26000, 0)  # 26000 tokens × 0.05 per million = 0.0013
                self.assertEqual(c.exception.codigo, 4)
                self.assertIn("teto de gasto: gasto", str(c.exception))
                self.assertIn("acima de", str(c.exception))
                ult = json.loads(self.livro.read_text().splitlines()[-1])
                self.assertEqual(ult["estado"], "recusada")
            else:
                cid = g.reservar("Qwen/Qwen3-Reranker-8B", 26000, 0)
                enviados.append(cid)
                self.assertEqual(len(enviados), 1)
            self.assertEqual(len(enviados), 0 if recusa else 1)

    def test_T64_AC6_estimar_conta_do_s5(self):
        """T-64: S5, 85 questions, K 20, 1300 tokens per pair, US$ 0.05 per 1M -> 2 210 000 tokens -> US$ 0.1105"""
        tok = 85 * 20 * 1300
        self.assertEqual(tok, 2_210_000)
        self.assertAlmostEqual(gasto.usd(tok, 0.05), 0.1105, places=6)
        linhas, total = estimar.s5({"media_pagina_tokens": 1300, "tokens_pergunta": 70, "perguntas_dev": 85}, gasto.carregar_precos(
            precos_fake(self.d, modelos={"Qwen/Qwen3-Reranker-0.6B": (0.01, None), "Qwen/Qwen3-Reranker-4B": (0.025, None),
                                         "Qwen/Qwen3-Reranker-8B": (0.05, None), "Qwen/Qwen3-Embedding-8B": (0.01, None)}), hoje=HOJE))
        oito20 = [l for l in linhas if l["braco"] == "rr:Qwen/Qwen3-Reranker-8B:20"][0]
        self.assertEqual(oito20["tokens"], 2_210_000)
        self.assertAlmostEqual(oito20["usd"], 0.1105, places=6)
        self.assertGreater(total, 0.2)

    def test_T65_AC6_comando_pago_imprime_estimativa_e_sai_4_antes_da_primeira_chamada(self):
        """T-65: a paid command whose whole estimate passes the limit exits 4 before the first call"""
        livro_com(self.d, [fechada(0.5)])
        g = self.guarda("avaliar-r2", True)
        with self.assertRaises(gasto.GastoError) as c:
            g.conferir_total(0.2)
        self.assertEqual(c.exception.codigo, 4)
        g.conferir_total(0.05)  # 0.5 + 0.05 < 0.6: ok


class TestLivro(Base):
    def test_T66_AC3_gasto_soma_fechada_falhou_e_reservada_aberta_e_vem_do_arquivo(self):
        """T-66: spent = real of `fechada` + est of `falhou` + est of `reservada` never closed; process B reads what A wrote"""
        g = self.guarda()
        a = g.reservar("Qwen/Qwen3-Embedding-0.6B", 1_000_000, 0)  # estimate US$ 0,01
        g.fechar(a, 900_000)
        b = g.reservar("Qwen/Qwen3-Embedding-0.6B", 1_000_000, 0)
        g.falhar(b)
        g.reservar("Qwen/Qwen3-Embedding-0.6B", 1_000_000, 0)  # never closed
        outro = self.guarda()  # "process B"
        self.assertAlmostEqual(outro.livro.gasto(), 0.009 + 0.01 + 0.01, places=9)
        estados = [json.loads(l)["estado"] for l in self.livro.read_text().splitlines()]
        self.assertEqual(estados, ["estimada", "reservada", "fechada", "estimada", "reservada", "falhou", "estimada", "reservada"])

    def test_T67_AC3_linha_truncada_ou_livro_sumido_com_relatorio_sai_4(self):
        """T-67: a truncated line -> exit 4; missing ledger while an s*-r2-*.md exists -> exit 4; missing without reports -> 0 spent"""
        self.assertEqual(self.guarda().livro.gasto(), 0)
        livro_com(self.d, [fechada(0.1)])
        with self.livro.open("a") as f:
            f.write('{"t": "2026-12-21T1')
        with self.assertRaises(gasto.GastoError) as c:
            self.guarda().reservar("Qwen/Qwen3-Embedding-0.6B", 10, 0)
        self.assertEqual(c.exception.codigo, 4)
        self.assertIn("livro de gasto ausente ou corrompido", str(c.exception))
        self.livro.unlink()
        (self.d / "s3-r2-fumaca.md").write_text("x", encoding="utf-8")
        with self.assertRaises(gasto.GastoError) as c:
            self.guarda().reservar("Qwen/Qwen3-Embedding-0.6B", 10, 0)
        self.assertIn("livro de gasto ausente ou corrompido", str(c.exception))

    def test_T68_AC3_livro_so_de_acrescimo_com_trava_fcntl(self):
        """T-68: the ledger is opened for append only and under fcntl.flock"""
        src = (RAIZ / "gasto.py").read_text(encoding="utf-8")
        self.assertIn("fcntl.flock", src)
        self.assertIn("LOCK_EX", src)
        g = self.guarda()
        g.reservar("Qwen/Qwen3-Embedding-0.6B", 10, 0)
        antes = self.livro.read_text()
        g.reservar("Qwen/Qwen3-Embedding-0.6B", 10, 0)
        self.assertTrue(self.livro.read_text().startswith(antes))

    def test_TCP15_leitura_espera_a_linha_que_outra_thread_escreve_sob_trava(self):
        """T-CP-15: while one thread holds the lock with half a line written, a read from another thread waits for the whole line instead of exiting 4"""
        import threading
        livro_com(self.d, [fechada(0.1)])
        g = self.guarda()
        res = {}

        def ler():
            try:
                res["gasto"] = g.livro.gasto()
                res["cid"] = g.reservar("Qwen/Qwen3-Embedding-0.6B", 10, 0)
            except gasto.GastoError as e:
                res["erro"] = str(e)

        def meia_linha(escrever):
            linha = json.dumps(fechada(0.2, "c2")) + "\n"
            with self.livro.open("a", encoding="utf-8") as f:  # a write cut in two, as at a page boundary
                f.write(linha[:20]); f.flush()
                t = threading.Thread(target=ler); t.start()
                t.join(0.5)  # before the fix the reader fails here, on the half line
                f.write(linha[20:]); f.flush()
            return t
        t = g.livro.sob_trava(meia_linha)
        t.join(5)
        self.assertFalse(t.is_alive())
        self.assertNotIn("erro", res, res.get("erro"))
        self.assertAlmostEqual(res["gasto"], 0.3, places=9)
        self.assertEqual(res["cid"], "c0003")

    def test_TCP16_ler_dentro_da_propria_trava_nao_trava(self):
        """T-CP-16: reading the ledger inside `sob_trava` on the same thread (as `reservar` and `lat-s1` do) returns at once"""
        import threading
        livro_com(self.d, [fechada(0.1)])
        lv = gasto.Livro(self.livro)
        res = {}
        t = threading.Thread(target=lambda: res.update(g=lv.sob_trava(lambda escrever: lv.gasto())))
        t.start(); t.join(5)
        self.assertFalse(t.is_alive(), "deadlock")
        self.assertAlmostEqual(res["g"], 0.1, places=9)


class TestFechar(Base):
    def test_T69_AC4_fecha_com_contagem_da_api_e_guarda_custo_bruto_sem_somar(self):
        """T-69: est 1000 tokens, API 900 -> `fechada` with 900 x price; raw cost kept in the line, not added"""
        g = self.guarda()
        cid = g.reservar("Qwen/Qwen3-Embedding-0.6B", 1000, 0)
        g.fechar(cid, 900, bruto={"estimated_cost": 123.0})
        ult = json.loads(self.livro.read_text().splitlines()[-1])
        self.assertEqual((ult["estado"], ult["tokens_api"]), ("fechada", 900))
        self.assertAlmostEqual(ult["usd_real"], 900 * 0.01 / 1e6, places=12)
        self.assertEqual(ult["bruto"], {"estimated_cost": 123.0})
        self.assertAlmostEqual(g.livro.gasto(), 900 * 0.01 / 1e6, places=12)

    def test_T70_AC4_sem_contagem_fecha_pela_estimativa_e_acima_de_1_5x_sai_4(self):
        """T-70: no token count -> closed with the estimate `'sem contagem da API'`; API 1600 for est 1000 -> line written, exit 4"""
        g = self.guarda()
        cid = g.reservar("Qwen/Qwen3-Embedding-0.6B", 1000, 0)
        g.fechar(cid, None)
        ult = json.loads(self.livro.read_text().splitlines()[-1])
        self.assertEqual(ult["estado"], "fechada")
        self.assertIn("sem contagem da API", ult["nota"])
        self.assertAlmostEqual(ult["usd_real"], 1000 * 0.01 / 1e6, places=12)
        cid = g.reservar("Qwen/Qwen3-Embedding-0.6B", 1000, 0)
        with self.assertRaises(gasto.GastoError) as c:
            g.fechar(cid, 1600)
        self.assertEqual(c.exception.codigo, 4)
        self.assertIn("estimador abaixo do real", str(c.exception))
        ult = json.loads(self.livro.read_text().splitlines()[-1])
        self.assertEqual((ult["estado"], ult["tokens_api"]), ("fechada", 1600))

    def test_T71_AC4_chat_soma_entrada_e_saida_com_precos_diferentes(self):
        """T-71: chat closes with prompt_tokens x in-price + completion_tokens x out-price"""
        g = self.guarda()
        m = "exemplo/llm-de-teste"
        cid = g.reservar(m, 1000, 200)
        g.fechar(cid, 800, tokens_saida=150)
        ult = json.loads(self.livro.read_text().splitlines()[-1])
        self.assertAlmostEqual(ult["usd_real"], 800 * 0.02 / 1e6 + 150 * 0.04 / 1e6, places=12)


class TestPrecos(Base):
    def test_T72_AC5_preco_ausente_ou_de_outro_dia_sai_4_antes_da_chamada(self):
        """T-72: model missing or `acessado_em` not today -> exit 4 `'preço não lido hoje: <modelo>'`, nothing written"""
        with self.assertRaises(gasto.GastoError) as c:
            self.guarda().reservar("Qwen/Qwen3-Embedding-4B", 10, 0)
        self.assertEqual(c.exception.codigo, 4)
        self.assertIn("preço não lido hoje: Qwen/Qwen3-Embedding-4B", str(c.exception))
        with self.assertRaises(gasto.GastoError) as c:
            self.guarda(hoje="2026-12-22").reservar("Qwen/Qwen3-Embedding-0.6B", 10, 0)
        self.assertIn("preço não lido hoje", str(c.exception))
        self.assertFalse(self.livro.exists())

    def test_T73_AC5_exemplo_de_precos_do_readme_e_ficticio_e_valido(self):
        """T-73: README's price example is marked fictitious and parses as a price file: every model has price, https source and `acessado_em`; one has `usd_1m_saida`; another day -> exit 4"""
        t = (RAIZ / "README.md").read_text(encoding="utf-8")
        sec = t[t.index("## Prices"):]
        self.assertIn("fictitious", sec[:sec.index("```json")])
        bloco = sec[sec.index("```json") + 7:sec.index("```", sec.index("```json") + 7)]
        dados = json.loads(bloco)["modelos"]
        self.assertGreaterEqual(len(dados), 2)
        for m, v in dados.items():
            self.assertTrue(m.startswith("exemplo/"), m)
            self.assertTrue(v["fonte"].startswith("https://"), m)
            self.assertRegex(v["acessado_em"], r"^\d{4}-\d\d-\d\d$")
            self.assertGreater(v["usd_1m_entrada"], 0)
        self.assertTrue(any(v["usd_1m_saida"] is not None for v in dados.values()))
        arq = Path(self.d) / "precos-exemplo.json"; arq.write_text(bloco, encoding="utf-8")
        m, v = next(iter(dados.items()))
        self.assertEqual(gasto.carregar_precos(arq, hoje=v["acessado_em"]).preco(m)[0], v["usd_1m_entrada"])
        with self.assertRaises(gasto.GastoError) as c:
            gasto.carregar_precos(arq, hoje="2000-01-02").preco(m)
        self.assertEqual(c.exception.codigo, 4)

class FakeSender:
    def __init__(self, respostas):
        self.respostas = list(respostas); self.chamadas = []
    def __call__(self, url, cabecalhos, corpo, timeout):
        self.chamadas.append((url, dict(cabecalhos), json.loads(corpo), timeout))
        return self.respostas.pop(0)


class TestCliente(Base):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(api_braco, "API_PERMITIDOS", frozenset({"srd-a", "livro-b"})); p.start(); self.addCleanup(p.stop)

    def cliente(self, sender, **kw):
        esperas = kw.pop("esperas", [])
        return api_braco.Cliente(KEY, sender=sender, guarda=self.guarda(), licencas={"srd-a": "CC-BY-4.0", "livro-b": "desconhecida"}, saidas={"srd-a": "api", "livro-b": "api"},
                                 perguntas={"Qual é a CA?"}, esperar=esperas.append, **kw), esperas

    def test_T74_AC7_urls_cabecalho_timeout_e_sem_service_tier(self):
        """T-74: key only in the Bearer header, 3 official URLs, 30 s timeout, no service_tier"""
        s = FakeSender([(200, {"data": [{"embedding": [1.0, 0.0]}], "usage": {"prompt_tokens": 20}}),
                        (200, {"scores": [0.9, 0.1], "input_tokens": 50}),
                        (200, {"choices": [{"message": {"content": "[2]"}}], "usage": {"prompt_tokens": 10, "completion_tokens": 3}})])
        c, _ = self.cliente(s)
        v = c.embeddings("Qwen/Qwen3-Embedding-0.6B", [[api_braco.pergunta("Qual é a CA?")]])
        self.assertEqual(v, [[1.0, 0.0]])
        sc = c.rerank("Qwen/Qwen3-Reranker-8B", [api_braco.pergunta("Qual é a CA?")], [[api_braco.pagina("srd-a", "texto a")], [api_braco.pagina("srd-a", "texto b")]])
        self.assertEqual(sc, [0.9, 0.1])
        txt = c.chat("exemplo/llm-de-teste", [api_braco.instrucao(api_braco.PROMPT_CHUNK), api_braco.pagina("srd-a", "1: linha")], 200)
        self.assertEqual(txt, "[2]")
        urls = [x[0] for x in s.chamadas]
        self.assertEqual(urls, ["https://api.exemplo.invalid/v1/openai/embeddings", "https://api.exemplo.invalid/v1/inference/Qwen/Qwen3-Reranker-8B",
                                "https://api.exemplo.invalid/v1/openai/chat/completions"])
        for _, cab, corpo, tmo in s.chamadas:
            self.assertEqual(cab["Authorization"], f"Bearer {KEY}")
            self.assertEqual(tmo, 30)
            self.assertNotIn("service_tier", json.dumps(corpo))
            self.assertNotIn(KEY, json.dumps(corpo))

    def test_T75_AC7_429_tenta_3_vezes_com_esperas_de_1_e_2_s_e_depois_sai_5(self):
        """T-75: 429 x3 -> waits 1 s and 2 s, then `'API falhou: 429'` (code 5); the failed call counts in the ledger as `falhou`"""
        s = FakeSender([(429, {}), (429, {}), (429, {})])
        c, esperas = self.cliente(s)
        with self.assertRaises(api_braco.ApiError) as e:
            c.embeddings("Qwen/Qwen3-Embedding-0.6B", [[api_braco.pergunta("Qual é a CA?")]])
        self.assertEqual(e.exception.codigo, 5)
        self.assertIn("API falhou: 429", str(e.exception))
        self.assertEqual(esperas, [1, 2])
        self.assertEqual(len(s.chamadas), 3)
        self.assertEqual(json.loads(self.livro.read_text().splitlines()[-1])["estado"], "falhou")

    def test_T76_AC7_5xx_e_depois_ok_conta_uma_chamada_so(self):
        """T-76: 503 then 200 -> the vectors come back and the ledger closes once"""
        s = FakeSender([(503, {}), (200, {"data": [{"embedding": [0.5]}], "usage": {"prompt_tokens": 20}})])
        c, esperas = self.cliente(s)
        self.assertEqual(c.embeddings("Qwen/Qwen3-Embedding-0.6B", [[api_braco.pergunta("Qual é a CA?")]]), [[0.5]])
        self.assertEqual(esperas, [1])
        estados = [json.loads(l)["estado"] for l in self.livro.read_text().splitlines()]
        self.assertEqual(estados.count("fechada"), 1)

    def test_T77_AC7_sem_chave_nao_ha_cliente_e_nenhuma_linha_no_livro(self):
        """T-77: no key -> from_env returns None; ledger untouched"""
        os.environ.pop("LAB_API_KEY", None)
        self.assertIsNone(api_braco.Cliente.do_ambiente(guarda=self.guarda(), licencas={}, perguntas=set()))
        self.assertFalse(self.livro.exists())

    def test_T78_AC8_texto_de_outra_origem_sai_2_antes_de_qualquer_chamada(self):
        """T-78: chunk of a doc with license `'desconhecida'`, a question outside the lab files, or free text -> exit 2, sender called 0 times"""
        s = FakeSender([])
        c, _ = self.cliente(s)
        for partes in ([api_braco.pagina("livro-b", "trecho")], [api_braco.pergunta("pergunta de outro lugar")], [("livre", "qualquer coisa", None)]):
            with self.assertRaises(api_braco.ApiError) as e:
                c.embeddings("Qwen/Qwen3-Embedding-0.6B", [partes])
            self.assertEqual(e.exception.codigo, 2)
        self.assertEqual(s.chamadas, [])
        self.assertFalse(self.livro.exists())

    def test_T79_AC8_marcador_da_chave_sai_0_vezes_em_saida_livro_e_erros(self):
        """T-79: `sk-TESTE0000` appears 0 times in stdout, stderr, ledger and error messages, including a failure"""
        import contextlib, io
        s = FakeSender([(500, {"error": KEY}), (500, {}), (500, {})])
        c, _ = self.cliente(s)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            with self.assertRaises(api_braco.ApiError) as e:
                c.embeddings("Qwen/Qwen3-Embedding-0.6B", [[api_braco.pergunta("Qual é a CA?")]])
        for t in (out.getvalue(), err.getvalue(), self.livro.read_text(), str(e.exception), repr(e.exception)):
            self.assertNotIn(KEY, t)

    def test_T80_AC4_cliente_fecha_com_a_contagem_da_api_de_cada_tipo(self):
        """T-80: embeddings usage.prompt_tokens, rerank input_tokens, chat prompt+completion are what the ledger closes with"""
        s = FakeSender([(200, {"data": [{"embedding": [1.0]}], "usage": {"prompt_tokens": 21}}),
                        (200, {"scores": [0.5], "input_tokens": 40}),
                        (200, {"choices": [{"message": {"content": "[]"}}], "usage": {"prompt_tokens": 9, "completion_tokens": 2}})])
        c, _ = self.cliente(s)
        c.embeddings("Qwen/Qwen3-Embedding-0.6B", [[api_braco.pergunta("Qual é a CA?")]])
        c.rerank("Qwen/Qwen3-Reranker-8B", [api_braco.pergunta("Qual é a CA?")], [[api_braco.pagina("srd-a", "x")]])
        c.chat("exemplo/llm-de-teste", [api_braco.instrucao(api_braco.PROMPT_CHUNK), api_braco.pagina("srd-a", "1: x")], 200)
        fech = [json.loads(l) for l in self.livro.read_text().splitlines() if '"fechada"' in l]
        self.assertEqual([f["tokens_api"] for f in fech], [21, 40, 11])


class TestRam(unittest.TestCase):
    def cg(self, d, mx, atual, inativo=None):
        d = Path(d)
        (d / "memory.max").write_text(str(int(mx * 2**30))); (d / "memory.current").write_text(str(int(atual * 2**30)))
        if inativo is not None:
            (d / "memory.stat").write_text(f"anon 1000\ninactive_file {int(inativo * 2**30)}\nfile 5\n")

    def test_T81_AC9_cache_de_arquivo_inativo_conta_como_livre(self):
        """T-81: max 4 GiB, current 3.9 GiB, inactive_file 3.0 GiB -> starts; inactive_file 0 -> RamError `'teto de RAM'`"""
        with tempfile.TemporaryDirectory() as d:
            self.cg(d, 4, 3.9, 3.0)
            ram.checar_inicio(d)
            self.cg(d, 4, 3.9, 0)
            with self.assertRaises(ram.RamError) as e:
                ram.checar_inicio(d)
            self.assertIn("teto de RAM", str(e.exception))

    def test_T82_AC9_rss_acima_de_2_5_gib_para_e_nao_ha_fadvise(self):
        """T-82: process RSS above 2.5 GiB stops; no posix_fadvise anywhere in the sources"""
        with self.assertRaises(ram.RamError):
            ram.checar_pico(rss=int(2.6 * 2**30))
        for f in RAIZ.glob("*.py"):
            self.assertNotIn("posix_fadvise", f.read_text(encoding="utf-8"), f.name)

    def test_T83_AC9_lab_traduz_teto_de_ram_em_exit_3(self):
        """T-83: lab.py maps RamError to exit 3"""
        import lab
        with tempfile.TemporaryDirectory() as d:
            c = Path(d) / "cg"; c.mkdir()
            self.cg(c, 4, 3.9, 0)
            antigo = ram.CGROUP_DIR
            ram.CGROUP_DIR = c
            try:
                rc = lab.main(["indexar", "--chunk", "pagina"], base=d)
            finally:
                ram.CGROUP_DIR = antigo
            self.assertEqual(rc, 3)


class TestComumR2(unittest.TestCase):
    def test_T84_AC24_so_o_api_braco_importa_urllib_e_so_dentro_de_funcao_no_lab(self):
        """T-84: only `api_braco.py` imports urllib.request; `lab.py` and `rodada*` modules import `api_braco` only inside functions"""
        for f in RAIZ.glob("*.py"):
            t = ast.parse(f.read_text(encoding="utf-8"))
            for n in ast.walk(t):
                mods = [a.name for a in n.names] if isinstance(n, ast.Import) else ([n.module or ""] if isinstance(n, ast.ImportFrom) else [])
                if f.name != "api_braco.py":
                    self.assertFalse([m for m in mods if m.startswith("urllib")], f.name)
            if f.name == "api_braco.py":
                # latency round: http.client is now allowed, only here; socket stays forbidden
                proibidos = {"socket", "requests", "httpx", "subprocess", "axon", "gnomon"}
                for n in ast.walk(t):
                    mods = [a.name.split(".")[0] for a in n.names] if isinstance(n, ast.Import) else ([(n.module or "").split(".")[0]] if isinstance(n, ast.ImportFrom) else [])
                    self.assertFalse(set(mods) & proibidos)
            else:
                for n in t.body:  # module level
                    mods = [a.name for a in n.names] if isinstance(n, ast.Import) else ([n.module or ""] if isinstance(n, ast.ImportFrom) else [])
                    self.assertNotIn("api_braco", mods, f.name)

    def test_T85_AC25_sem_pacote_novo_e_sem_nome_do_arquivo_de_respostas_final(self):
        """T-85: requirements.txt unchanged since round 1 except the pypdf line; no source names `s5-respostas-final.jsonl` except round-1 `s5.py`"""
        req = (RAIZ / "requirements.txt").read_bytes()
        self.assertEqual(req.count(b"\npypdf==7.4.2\n"), 1)
        # with the pypdf line swapped back, the file is the one round 1 pinned
        sha = hashlib.sha256(req.replace(b"\npypdf==7.4.2\n", b"\npypdf==5.1.0\n")).hexdigest()
        self.assertEqual(sha, "87fdf6751baa0190ea41f5942a33e47cac6156e3b1f4d775510ac03660d2aec1")
        novos = ["gasto.py", "estimar.py", "metas_r2.py", "api_braco.py"]
        for n in novos:
            self.assertNotIn("s5-respostas-final", (RAIZ / n).read_text(encoding="utf-8"))

    def test_T86_AC26_estimar_termina_com_veredito_humano_e_nao_imprime_palavra_proibida(self):
        """T-86: the estimate report ends with `'veredito: humano'` and never prints a forbidden verdict word"""
        txt = estimar.relatorio("S5", [{"braco": "a", "textos": 1, "tokens": 10, "preco": 0.05, "usd": 0.0000005}], 0.0000005)
        self.assertTrue(txt.rstrip().endswith("veredito: humano"))
        for p in ("aprovado", "reprovado", "seguir", "parar"):
            self.assertNotIn(p, txt.lower())

    def test_T87_AC27_readme_diz_o_que_o_plano_manda(self):
        """T-87: README.md states the API commands, exit codes 4 and 5, the key procedure, the three spend limits from metas_r2 and what leaves the machine"""
        t = (RAIZ / "README.md").read_text(encoding="utf-8")
        limites = [f"US$ {v:.2f}" for v in (metas_r2.GASTO_DEV_USD, metas_r2.GASTO_PARADA_USD, metas_r2.TETO_USD)]
        for trecho in ["estimar --slice", "avaliar-r2", "final-r2", "LAB_API_BASE", "LAB_API_KEY", "LAB_LLM_MODELO", "https://",
                       "echo", "set -x", "CC-BY-4.0", "API_PERMITIDOS", "\n| 4 |", "\n| 5 |"] + limites:
            self.assertIn(trecho, t)

if __name__ == "__main__":
    unittest.main()
