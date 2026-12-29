"""Data agent, third slice: the 5 models, the correction, the cache count and the spending stop, with a fake sender (no paid call, no network)."""
import contextlib, hashlib, importlib.util, io, json, math, os, re, sys, tempfile, threading, unittest, uuid
from pathlib import Path
from unittest import mock
import agente_dados, api_braco, gasto, modelos_agente, relatorio_gasto, sandbox_codigo
from tests.apoio_sandbox import RAIZ, ContaProcessos, exigir_sandbox

M = modelos_agente
HOJE = "2026-12-26"
TABELA = {  # nickname: (id, host, in, out, cache read, cache write, write origin); public prices, read on the date and at the source beside each line
    "deepseek": ("deepseek-ai/DeepSeek-V4.1-Flash-1214", "api.deepinfra.com", 0.098, 0.294, 0.0029, 0.098, "cobrado como entrada"),  # 2026-12-26, https://deepinfra.com/pricing, https://docs.deepinfra.com/chat/prompt-cache-retention.md
    "luna": ("openai/gpt-6-luna", "openrouter.ai", 0.10, 0.50, 0.01, 0.125, "lido"),  # 2026-12-26, openrouter.ai
    "haiku": ("claude-haiku-5-5", "api.anthropic.com", 0.10, 0.50, 0.01, 0.125, "lido"),  # 2026-12-26, platform.claude.com
    "gpt-oss": ("openai/gpt-oss-120b", "api.groq.com", 0.33, 0.71, 0.165, 0.33, "cobrado como entrada"),  # 2026-12-26, https://console.groq.com/docs/prompt-caching, https://console.groq.com/docs/rate-limits
    "gemini": ("gemini-3.1-flash-lite", "generativelanguage.googleapis.com", 0.25, 1.50, 0.025, 0.25, "cobrado como entrada"),  # 2026-12-26, https://ai.google.dev/gemini-api/docs/pricing, https://ai.google.dev/gemini-api/docs/caching
}
GASTO = (RAIZ / "exemplos" / "gasto-ficticio.jsonl").read_bytes().rstrip(b"\n") + b"\n"
OPERACAO = (RAIZ / "exemplos" / "operacao-ficticia.csv").read_bytes().rstrip(b"\n") + b"\n"
TOTAL = "Quanto foi gasto no total?"


def precos(hoje=HOJE, **troca):
    m = {}
    for ap, (mid, _, pi, po, pl, pg, og) in TABELA.items():
        m[mid] = {"acessado_em": hoje, "usd_1m_entrada": pi, "usd_1m_saida": po, "usd_1m_cache_lido": pl,
                  "usd_1m_cache_gravado": pg, "origem_cache_lido": "lido", "origem_cache_gravado": og}
    for ap, campos in troca.items():
        m[TABELA[ap.replace("_", "-")][0]].update(campos)
    return {"modelos": m}


def enc(texto):
    """How a text appears inside a JSON body."""
    return json.dumps(texto, ensure_ascii=False)[1:-1].encode("utf-8")


def bloco(codigo):
    return "Segue o código.\n\n```python\n" + codigo + "\n```\n"


def ok_openai(texto, prompt=1520, cached=1400, saida=300, detalhes=True):
    uso = {"prompt_tokens": prompt, "completion_tokens": saida}
    if detalhes:
        uso["prompt_tokens_details"] = {"cached_tokens": cached}
    return 200, {"choices": [{"message": {"role": "assistant", "content": texto}}], "usage": uso}


def ok_anthropic(texto, entrada=120, lidos=1400, gravados=0, saida=300):
    return 200, {"content": [{"type": "text", "text": texto}],
                 "usage": {"input_tokens": entrada, "cache_read_input_tokens": lidos, "cache_creation_input_tokens": gravados, "output_tokens": saida}}


def ok(ap, texto):
    return ok_anthropic(texto) if ap == "haiku" else ok_openai(texto)


class Envio:
    """Fake sender: records (url, headers, body) and answers from a list (the last one repeats)."""

    def __init__(self, *respostas, antes=None):
        self.respostas, self.chamadas, self.antes = list(respostas), [], antes

    def __call__(self, url, cabecalhos, corpo, timeout):
        self.chamadas.append((url, dict(cabecalhos), corpo, timeout))
        if self.antes:
            self.antes(len(self.chamadas))
        r = self.respostas[min(len(self.chamadas), len(self.respostas)) - 1]
        return r(len(self.chamadas)) if callable(r) else r


class Base(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = Path(d.name)
        self.livro = self.dir / "gasto-agente.jsonl"
        self.precos = self.dir / "precos-agente.json"
        self.precos.write_text(json.dumps(precos()), encoding="utf-8")
        self.chave = "falsa-" + uuid.uuid4().hex
        self.esperas = []

    def guarda(self, hoje=HOJE):
        return gasto.Guarda(self.livro, self.precos, "perguntar", "agente", hoje=hoje, limites=M.LIMITES)

    def real(self, ap, envio, pendente=None, guarda=None, teto=None):
        g = guarda or self.guarda()
        pior = M.pior_envio(g, ap)
        orc = M.Orcamento(g.livro, teto or M.TETO_USD, pendente=3 * pior if pendente is None else pendente)
        return M.ModeloReal(ap, g, orc, lambda: self.chave, envio, esperar=self.esperas.append)

    def corpos(self, envio):
        return [json.loads(c[2].decode("utf-8")) for c in envio.chamadas]


class TestCorrecao(Base):
    def test_SB21_correcao_leva_so_pergunta_codigo_nome_do_erro_e_linha(self):
        """T-SB-21: a failed attempt asks for a correction with only the question, the last code, the error name from a fixed list of 16 (other names become `Error`) and the line"""
        self.assertEqual(len(M.ERROS), 16)
        for nome in ("limite de memória", "limite de CPU", "limite de relógio", "limite de saída", "saída inválida", "sem bloco de código"):
            self.assertIn(nome, M.ERROS)
        self.assertEqual(M.erro_para_modelo("KeyError"), "KeyError")
        self.assertEqual(M.erro_para_modelo("MinhaClasse"), "Error")
        self.assertEqual(M.erro_para_modelo(None), "Error")
        v = M.texto_variavel(TOTAL, 2, {"codigo": "x = 1\n", "erro": "KeyError: 'US$ 0.5 da linha c0004'", "linha": 7})
        self.assertIn("Error", v)
        self.assertNotIn("US$ 0.5", v)
        v = M.texto_variavel(TOTAL, 2, {"codigo": "x = 1\n" * 7, "erro": "KeyError", "linha": 7})
        self.assertIn("Erro: KeyError na linha 7", v)
        self.assertIn("x = 1", v)
        self.assertEqual(M.texto_variavel(TOTAL, 2, {"codigo": "x", "erro": "KeyError", "linha": 70000}).count("70000"), 0)  # more than 16 bits: no line

    def test_SB22_keyerror_dos_dados_vira_so_keyerror_linha_7(self):
        """T-SB-22: `KeyError: 'US$ 0.5 da linha c0004'` raised by data in the sandbox reaches the provider as `KeyError`, line 7, without the message"""
        exigir_sandbox(self)
        dado = json.dumps({"id": "c0004", "estado": "fechada", "nota": "US$ 0.5 da linha c0004"}).encode() + b"\n"
        falha = "import json\nlinhas = []\nfor t in open('/gasto.jsonl'):\n    linhas.append(json.loads(t))\nd = {}\nultima = linhas[-1]\nd[ultima['nota']]\n"
        certo = 'import json\nprint(json.dumps({"valor": 1}))'
        envio = Envio(ok_openai(bloco(falha.rstrip("\n"))), ok_openai(bloco(certo)))
        m = self.real("deepseek", envio)
        r = agente_dados.responder(TOTAL, m, dado, OPERACAO)
        self.assertTrue(r["ok"], r)
        self.assertEqual(len(envio.chamadas), 2)
        segundo = envio.chamadas[1][2].decode("utf-8")
        self.assertIn("KeyError na linha 7", json.loads(segundo)["messages"][1]["content"])
        self.assertNotIn("US$ 0.5", segundo)
        self.assertNotIn("c0004", segundo)

    def test_SB23_marca_dos_dados_nunca_vai_ao_provedor(self):
        """T-SB-23: with a unique mark in one line of each data file, no request body holds it, also when the code prints it, puts it in the error message or names the error class after it"""
        exigir_sandbox(self)
        marca = "MARCA" + uuid.uuid4().hex
        g = GASTO + json.dumps({"id": "c9999", "estado": "fechada", "nota": marca}).encode() + b"\n"
        o = OPERACAO + f"2026-02-01,0,50,1,0,0,0,{marca}\n".encode()
        ler = "import json\nm = [json.loads(t) for t in open('/gasto.jsonl') if t.strip()][-1]['nota']\n"
        codigos = [ler + "print(m)\nraise ValueError(m)",
                   ler + "raise KeyError(m)",
                   ler + "raise type(m, (Exception,), {})()",
                   ler + "print(json.dumps({'erro': m, 'linha': 1}))",
                   "import csv\nm = list(csv.DictReader(open('/operacao.csv')))[-1]['nota']\nprint('{\"valor\": \"' + m + '\"}')\nprint(m)"]
        for c in codigos:
            envio = Envio(ok_openai(bloco(c)))
            r = agente_dados.responder(TOTAL, self.real("luna", envio), g, o)
            self.assertFalse(r["ok"], c)
            self.assertEqual(len(envio.chamadas), 3)
            for _, cab, corpo, _ in envio.chamadas:
                self.assertEqual(corpo.count(marca.encode()), 0, c)
                self.assertNotIn(marca, json.dumps(cab))
        # control: the mark is in the data the code reads
        r = sandbox_codigo.rodar(ler + "print(json.dumps({'valor': m}))", g, o)
        self.assertEqual(r.get("valor"), marca)

    def test_SB24_tres_falhas_saem_com_7_com_o_motivo_de_cada(self):
        """T-SB-24: when the 3 attempts fail the command exits 7, says why each one failed and shows no value"""
        exigir_sandbox(self)
        resp = self.dir / "r.json"
        resp.write_text(json.dumps({"respostas": {TOTAL: ["só texto", bloco("print(1, 2)"), bloco("x = 1 / 0")]}}), encoding="utf-8")
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(M, "RESPOSTAS_FALSAS", resp):
            rc = agente_dados.main([TOTAL], out, err)
        self.assertEqual(rc, 7, err.getvalue())
        t = out.getvalue()
        self.assertIn("sem resposta válida em 3 tentativas", t)
        self.assertIn("tentativa 1 falhou: sem bloco de código", t)
        self.assertIn("tentativa 2 falhou: saída inválida", t)
        self.assertIn("tentativa 3 falhou: erro: ZeroDivisionError na linha 1", t)
        self.assertNotIn("resposta:", t)


class TestPedidos(Base):
    def test_SB25_cinco_enderecos_ids_esforco_low_sem_temperature(self):
        """T-SB-25: requests go only to the 5 fixed addresses and ids, with effort `low`, at most 2,000 output tokens, no `temperature` and no paid cache option"""
        self.assertEqual(M.APELIDOS, tuple(TABELA))
        for ap, (mid, host, *_ ) in TABELA.items():
            url, cab, corpo = M.pedido(ap, M.texto_variavel(TOTAL))
            self.assertTrue(url.startswith(f"https://{host}/"), url)
            d = json.loads(corpo)
            self.assertEqual(d["model"], mid)
            self.assertEqual(d["max_tokens"], 2000)
            texto = json.dumps(d)
            for proibido in ("temperature", "prompt_cache_options", "cached_content", "ttl"):
                self.assertNotIn(proibido, texto)
            esforco = d.get("output_config", {}).get("effort") if ap == "haiku" else \
                d.get("reasoning", {}).get("effort") if ap == "luna" else d.get("reasoning_effort")
            self.assertEqual(esforco, "low", ap)
            self.assertNotIn("authorization", json.dumps(cab).lower())  # the key enters only at send time
            self.assertNotIn("x-api-key", json.dumps(cab).lower())
        self.assertEqual(len({M.pedido(ap, "x")[0] for ap in TABELA}), 5)

    def test_SB26_redirecionamento_e_erro_sem_reenviar(self):
        """T-SB-26: a redirect counts as an error and stops the model, with the key sent once; the real sender does not follow it"""
        envio = Envio((302, {}))
        m = self.real("gemini", envio)
        with self.assertRaises(M.ProvedorError) as e:
            m.pedir(TOTAL)
        self.assertNotIsInstance(e.exception, M.SemProvedor)
        self.assertEqual(len(envio.chamadas), 1)

        class Resp:
            status, will_close = 302, False

            def read(self):
                return b""

        class Conn:
            pedidos = []

            def request(self, *a, **k):
                Conn.pedidos.append(a)

            def getresponse(self):
                return Resp()

            def close(self):
                pass

        s = api_braco.SenderPersistente(fabrica=lambda host, timeout: Conn(), manter=False)
        self.assertEqual(s("https://api.groq.com/openai/v1/chat/completions", {}, b"{}", 60), (302, {}))
        self.assertEqual(len(Conn.pedidos), 1)

    def test_SB27_luna_fixa_o_provedor(self):
        """T-SB-27: the `luna` request pins the provider `openai`, with fallbacks off and required parameters"""
        d = json.loads(M.pedido("luna", "x")[2])
        self.assertEqual(d["provider"], {"order": ["openai"], "allow_fallbacks": False, "require_parameters": True})
        for ap in ("deepseek", "haiku", "gpt-oss", "gemini"):
            self.assertNotIn("provider", json.loads(M.pedido(ap, "x")[2]))

    def test_SB28_prefixo_fixo_antes_do_texto_variavel(self):
        """T-SB-28: the prefix has the same bytes in every question, attempt and model, 5,000 to 6,000 bytes, no date, question or data, before all variable text; `haiku` marks it `ephemeral`"""
        p = M.PREFIXO.encode("utf-8")
        self.assertTrue(5000 <= len(p) <= 6000, len(p))
        self.assertIsNone(re.search(r"\d{4}-\d{2}-\d{2}", M.PREFIXO))
        for linha in GASTO.decode().splitlines() + OPERACAO.decode().splitlines()[1:]:
            self.assertNotIn(linha, M.PREFIXO)
        self.assertNotIn(TOTAL, M.PREFIXO)
        self.assertEqual(len(re.findall(r"^Exemplo [12]:", M.PREFIXO, re.M)), 2)  # instructions, the columns of the 2 files and 2 examples
        self.assertIn("data,turno_parado_min", M.PREFIXO)
        variaveis = [M.texto_variavel(TOTAL), M.texto_variavel("Qual comando gastou mais?"),
                     M.texto_variavel(TOTAL, 2, {"codigo": "x = 1", "erro": "NameError", "linha": 1})]
        for ap in TABELA:
            for v in variaveis:
                corpo = M.pedido(ap, v)[2]
                d = json.loads(corpo)
                prefixo = d["system"][0]["text"] if ap == "haiku" else d["messages"][0]["content"]
                self.assertEqual(prefixo.encode("utf-8"), p)
                self.assertLess(corpo.index(enc(M.PREFIXO)), corpo.index(enc(v)))
                self.assertNotIn(v, prefixo)
        d = json.loads(M.pedido("haiku", "x")[2])
        self.assertEqual(d["system"][0]["cache_control"], {"type": "ephemeral"})
        self.assertEqual(json.dumps(d).count("cache_control"), 1)


class TestChaves(Base):
    def _main(self, *argv, env=None):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, env or {}, clear=False), mock.patch.object(gasto, "hoje_sp", lambda: HOJE):
            rc = agente_dados.main(list(argv), out, err)
        return rc, out.getvalue(), err.getvalue()

    def test_SB29_chave_so_pelo_caminho_e_so_no_cabecalho(self):
        """T-SB-29: the key comes only as a file path, is read at send time and goes only in the header to that model's address; 0 times in arguments, screen, error, repr, ledger and body"""
        exigir_sandbox(self)
        arq = self.dir / "chave"
        arq.write_text(self.chave + "\n", encoding="utf-8")
        envio = Envio(ok_anthropic(bloco('import json\nprint(json.dumps({"valor": 0.039}))')))
        with mock.patch.object(M, "enviador", lambda: envio), ContaProcessos() as c:
            rc, out, err = self._main(TOTAL, "--modelo", "haiku", "--livro", str(self.livro), "--precos", str(self.precos),
                                      env={"AGENTE_CHAVE_HAIKU_ARQUIVO": str(arq)})
        self.assertEqual(rc, 0, err)
        self.assertIn("resposta: 0.039", out)
        url, cab, corpo, _ = envio.chamadas[0]
        self.assertTrue(url.startswith("https://api.anthropic.com/"))
        self.assertEqual(cab.get("x-api-key"), self.chave)
        lugares = {"tela": out, "erro": err, "livro": self.livro.read_text(), "corpo": corpo.decode(), "args": json.dumps(c.cmds),
                   "outros cabeçalhos": json.dumps({k: v for k, v in cab.items() if k != "x-api-key"})}
        for nome, texto in lugares.items():
            self.assertNotIn(self.chave, texto, nome)
        self.assertNotIn(self.chave, repr(M.Chave(self.chave)))
        self.assertNotIn(self.chave, str(M.Chave(self.chave)))
        # read at send time: a new value in the file is the one sent
        arq.write_text("outra-" + self.chave + "\n", encoding="utf-8")
        envio2 = Envio(ok_openai(bloco('import json\nprint(json.dumps({"valor": 1}))')))
        with mock.patch.object(M, "enviador", lambda: envio2):
            self._main(TOTAL, "--modelo", "gemini", "--livro", str(self.livro), "--precos", str(self.precos),
                       env={"AGENTE_CHAVE_GEMINI_ARQUIVO": str(arq)})
        self.assertEqual(envio2.chamadas[0][1]["Authorization"], "Bearer outra-" + self.chave)

    def test_SB30_chave_ausente_vazia_ou_com_2_linhas_sai_com_2(self):
        """T-SB-30: a missing variable, an empty file or one with more than 1 line exits 2 naming the variable, without the content; `--pedir-chaves` outside a terminal exits 2"""
        envio = Envio(ok_openai("x"))
        base = (TOTAL, "--modelo", "gpt-oss", "--livro", str(self.livro), "--precos", str(self.precos))
        casos = {"ausente": None, "vazia": "", "duas linhas": self.chave + "\nmais\n"}
        with mock.patch.object(M, "enviador", lambda: envio):
            for nome, conteudo in casos.items():
                env = {}
                os.environ.pop("AGENTE_CHAVE_GPT_OSS_ARQUIVO", None)
                if conteudo is not None:
                    arq = self.dir / ("k-" + nome.replace(" ", "-"))
                    arq.write_text(conteudo, encoding="utf-8")
                    env = {"AGENTE_CHAVE_GPT_OSS_ARQUIVO": str(arq)}
                with ContaProcessos() as c:
                    rc, out, err = self._main(*base, env=env)
                self.assertEqual(rc, 2, nome)
                self.assertIn("AGENTE_CHAVE_GPT_OSS_ARQUIVO", err)
                self.assertNotIn(self.chave, out + err)
                self.assertEqual(c.cmds, [])
            with mock.patch.object(M, "_terminal", lambda: False):
                rc, out, err = self._main(*base, "--pedir-chaves")
            self.assertEqual(rc, 2)
            self.assertIn("--pedir-chaves", err)
        self.assertEqual(envio.chamadas, [])
        # in a terminal: hidden input, kept only in memory
        pedidas = []
        with mock.patch.object(M, "_terminal", lambda: True), mock.patch.object(M, "_oculto", lambda p: pedidas.append(p) or self.chave):
            chaves = M.chaves(["gpt-oss", "gemini"], pedir=True)
        self.assertEqual(len(pedidas), 2)
        self.assertEqual(chaves["gemini"](), self.chave)
        self.assertNotIn(self.chave, repr(chaves) + "".join(pedidas))

    def test_SB31_modelo_real_pede_livro_e_precos(self):
        """T-SB-31: a real model without `--livro` or `--precos` exits 2 before any process or send; an unknown nickname lists the known ones"""
        for argv in ([TOTAL, "--modelo", "haiku"], [TOTAL, "--modelo", "haiku", "--livro", str(self.livro)],
                     [TOTAL, "--modelo", "haiku", "--precos", str(self.precos)]):
            with ContaProcessos() as c:
                rc, out, err = self._main(*argv)
            self.assertEqual(rc, 2, argv)
            self.assertIn("--livro e --precos", err)
            self.assertEqual(c.cmds, [])
        rc, out, err = self._main(TOTAL, "--modelo", "outro")
        self.assertEqual(rc, 2)
        for ap in ("falso",) + M.APELIDOS:
            self.assertIn(ap, err)


class TestCache(Base):
    def test_SB32_contagem_separa_cache_e_ausente_e_nao_informado(self):
        """T-SB-32: the adapter splits input without cache, cache read, cache written and output; Anthropic 120 + 1,400 read and OpenAI 1,520 with 1,400 cached give the same count; a missing field is "não informado", never 0"""
        a = M.ler_uso("haiku", ok_anthropic("x")[1])
        o = M.ler_uso("luna", ok_openai("x")[1])
        self.assertEqual(a, {"entrada": 1520, "cache_lido": 1400, "cache_gravado": 0, "saida": 300})
        self.assertEqual(o, {"entrada": 1520, "cache_lido": 1400, "cache_gravado": None, "saida": 300})
        sem = M.ler_uso("gemini", ok_openai("x", detalhes=False)[1])
        self.assertEqual(sem, {"entrada": 1520, "cache_lido": None, "cache_gravado": None, "saida": 300})
        r = ok_openai("x")[1]
        r["usage"]["prompt_tokens_details"]["cache_write_tokens"] = 1000
        self.assertEqual(M.ler_uso("luna", r)["cache_gravado"], 1000)
        self.assertEqual(M.ler_uso("haiku", {"usage": {"input_tokens": 5, "output_tokens": 1}}),
                         {"entrada": 5, "cache_lido": None, "cache_gravado": None, "saida": 1})
        self.assertEqual(M.mostrar_tokens(None), "não informado")
        self.assertEqual(M.mostrar_tokens(0), "0")

    def test_SB33_livro_cobra_cada_parte_pelo_seu_preco(self):
        """T-SB-33: `haiku`, 120 without cache, 1,400 read, 300 out at 0.10, 0.01 and 0.50 per 1M costs US$ 0.000176 in the ledger"""
        g = self.guarda()
        cid = g.reservar_agente("claude-haiku-5-5", 2500, 2000)
        usd = g.fechar_cache(cid, entrada=1520, cache_lido=1400, cache_gravado=0, saida=300)
        self.assertAlmostEqual(usd, 0.000176, places=12)
        ult = gasto.Livro(self.livro).linhas()[-1]
        self.assertEqual((ult["estado"], ult["cache_lido"], ult["cache_gravado"], ult["tokens_api"]), ("fechada", 1400, 0, 1820))
        self.assertAlmostEqual(gasto.Livro(self.livro).gasto(), 0.000176, places=12)
        # write not reported: the part without cache pays the higher of input and cache write
        cid = g.reservar_agente("openai/gpt-6-luna", 2500, 2000)
        usd = g.fechar_cache(cid, entrada=1520, cache_lido=1400, cache_gravado=None, saida=300)
        self.assertAlmostEqual(usd, (120 * 0.125 + 1400 * 0.01 + 300 * 0.50) / 1e6, places=12)
        self.assertIsNone(gasto.Livro(self.livro).linhas()[-1]["cache_gravado"])

    def test_SB34_sem_cache_o_livro_e_o_relatorio_ficam_iguais_byte_a_byte(self):
        """T-SB-34: a call closed without cache through the existing paths leaves the ledger line and the `relatorio-gasto` output byte for byte as before; with cache the report adds 1 line"""
        copia = RAIZ / "tests" / "dados" / "relatorio_gasto_0d24f99.txt"  # the report as it was at 0d24f99, so no git history is needed
        self.assertEqual(hashlib.sha256(copia.read_bytes()).hexdigest(), "2455a1f7692a26915e782c84756b99adf556c36f3afc15aa494290e6cb08b321")
        base = copia.read_text(encoding="utf-8")
        arq_base = self.dir / "relatorio_base.py"
        arq_base.write_text(base, encoding="utf-8")
        spec = importlib.util.spec_from_file_location("relatorio_base", arq_base)
        antigo = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(antigo)

        def saida(mod, livro):
            out, err = io.StringIO(), io.StringIO()
            self.assertEqual(mod.main(["--livro", str(livro)], out, err), 0, err.getvalue())
            return out.getvalue()

        exemplo = RAIZ / "exemplos" / "gasto-ficticio.jsonl"
        self.assertEqual(saida(relatorio_gasto, exemplo), saida(antigo, exemplo))
        g = gasto.Guarda(self.livro, self.precos, "x", "S3", hoje=HOJE, limites=M.LIMITES)
        g.precos.modelos["m"] = {"acessado_em": HOJE, "usd_1m_entrada": 0.1, "usd_1m_saida": 0.5}
        cid = g.reservar("m", 100, 10)
        g.fechar(cid, 90, 9)
        self.assertNotIn("cache", self.livro.read_text())
        self.assertEqual(saida(relatorio_gasto, self.livro), saida(antigo, self.livro))
        cid = g.reservar_agente("claude-haiku-5-5", 2500, 2000)
        g.fechar_cache(cid, entrada=1520, cache_lido=1400, cache_gravado=0, saida=300)
        novo, velho = saida(relatorio_gasto, self.livro), saida(antigo, self.livro)
        self.assertIn("tokens em cache: 1400 lidos, 0 gravados, de 1520 de entrada (92,1%)", novo)
        extra = [l for l in novo.splitlines() if l not in velho.splitlines()]
        self.assertEqual(len(novo.splitlines()), len(velho.splitlines()) + 1, extra)


class TestReserva(Base):
    def test_SB35_reserva_usa_2_bytes_por_token_2000_de_saida_e_o_maior_preco(self):
        """T-SB-35: each send reserves 1 token per 2 bytes of the request text, 2,000 out and the higher of input and cache write prices"""
        envio = Envio(ok_anthropic(bloco("x")))
        self.real("haiku", envio).pedir(TOTAL)
        res = [l for l in gasto.Livro(self.livro).linhas() if l["estado"] == "reservada"][0]
        n = len((M.PREFIXO + M.texto_variavel(TOTAL)).encode("utf-8"))
        self.assertEqual(res["tokens_est"], math.ceil(n / 2) + 2000)
        self.assertAlmostEqual(res["usd_est"], (math.ceil(n / 2) * 0.125 + 2000 * 0.50) / 1e6, places=12)
        self.assertAlmostEqual(sum(M.pior_envio(self.guarda(), ap) for ap in TABELA), 0.011648, places=9)

    def test_SB36_recusa_antes_de_enviar(self):
        """T-SB-36: over 10,000 bytes, an input or output price not read today, or a cache price empty, 0 or without origin is refused before sending; a code block over 3,000 bytes is a failed attempt"""
        envio = Envio(ok_openai(bloco("x")))
        with self.assertRaises(gasto.GastoError):
            self.real("luna", envio).pedir("x" * 9000)
        trocas = [{"acessado_em": "2026-12-25"}, {"usd_1m_saida": None}, {"usd_1m_cache_lido": None}, {"usd_1m_cache_gravado": 0},
                  {"origem_cache_gravado": None}, {"origem_cache_lido": "inventado"}, {"usd_1m_cache_gravado": 0.3}]  # last: "cobrado como entrada" must equal the input price
        for t in trocas:
            self.precos.write_text(json.dumps(precos(gpt_oss=t)), encoding="utf-8")
            with self.assertRaises(gasto.GastoError, msg=t):
                self.real("gpt-oss", envio).pedir(TOTAL)
        self.assertEqual(envio.chamadas, [])
        self.assertFalse(self.livro.exists() and "reservada" in self.livro.read_text())
        grande = M.ModeloFalso({TOTAL: bloco("x = 1\n" * 600)})
        r = agente_dados.responder(TOTAL, grande, GASTO, OPERACAO, rodar=lambda *a: self.fail("rodou"))
        self.assertEqual(r["tentativas"], ["bloco grande demais"] * 3)

    def test_SB37_429_5xx_conexao_e_outro_erro(self):
        """T-SB-37: 429 waits 60 s and resends once; 5xx waits 2 s and resends once; a failed connection resends 0 times and counts the whole estimate; another error stops the model; each send has its own reservation"""
        texto = bloco("x")
        for status, espera in ((429, 60), (503, 2)):
            self.esperas.clear()
            envio = Envio((status, {}), ok_openai(texto))
            self.assertEqual(self.real("deepseek", envio).pedir(TOTAL), texto)
            self.assertEqual((len(envio.chamadas), self.esperas), (2, [espera]))
            envio = Envio((status, {}))
            with self.assertRaises(M.SemProvedor):
                self.real("deepseek", envio).pedir(TOTAL)
            self.assertEqual(len(envio.chamadas), 2)
        self.livro.unlink()
        envio = Envio((0, {}))
        m = self.real("deepseek", envio)
        with self.assertRaises(M.SemProvedor):
            m.pedir(TOTAL)
        self.assertEqual(len(envio.chamadas), 1)
        linhas = gasto.Livro(self.livro).linhas()
        self.assertEqual([l["estado"] for l in linhas], ["estimada", "reservada", "falhou"])
        self.assertAlmostEqual(gasto.Livro(self.livro).gasto(), linhas[-1]["usd_est"], places=12)
        envio = Envio((400, {}))
        with self.assertRaises(M.ProvedorError) as e:
            self.real("deepseek", envio).pedir(TOTAL)
        self.assertNotIsInstance(e.exception, M.SemProvedor)
        self.assertEqual(len(envio.chamadas), 1)
        envio = Envio((429, {}), ok_openai(texto))
        self.real("deepseek", envio).pedir(TOTAL)
        ids = {l["id"] for l in gasto.Livro(self.livro).linhas() if l["estado"] == "reservada"}
        self.assertEqual(len(ids), 1 + 1 + 2)  # one reservation per send


class TestTeto(Base):
    def test_SB38_perguntar_real_acima_do_teto_sai_com_4_sem_envio(self):
        """T-SB-38: `perguntar` with a real model sums the ledger and the worst case of 3 sends; above US$ 0.80 it exits 4 with 0 sends"""
        exigir_sandbox(self)
        arq = self.dir / "chave"
        arq.write_text(self.chave, encoding="utf-8")
        self.livro.write_text(json.dumps({"t": "x", "id": "c0001", "estado": "fechada", "usd_real": 0.79}) + "\n", encoding="utf-8")
        envio = Envio(ok_openai(bloco("x")))
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(M, "enviador", lambda: envio), mock.patch.dict(os.environ, {"AGENTE_CHAVE_GEMINI_ARQUIVO": str(arq)}), \
                mock.patch.object(gasto, "hoje_sp", lambda: HOJE):
            rc = agente_dados.main([TOTAL, "--modelo", "gemini", "--livro", str(self.livro), "--precos", str(self.precos)], out, err)
            self.assertEqual(rc, 4, err.getvalue())
            self.assertEqual(envio.chamadas, [])
            self.livro.write_text(json.dumps({"t": "x", "id": "c0001", "estado": "fechada", "usd_real": 0.70}) + "\n", encoding="utf-8")
            rc = agente_dados.main([TOTAL, "--modelo", "gemini", "--livro", str(self.livro), "--precos", str(self.precos)], out, err)
        self.assertEqual(rc, 7, err.getvalue())  # control: with room it sends ("x" is no valid answer)
        self.assertEqual(len(envio.chamadas), 3)

    def test_SB39_fumaca_aceita_2_reenvios_do_gemini_e_recusa_o_3o(self):
        """T-SB-39: with every send at the worst price, the smoke budget (2 questions x 5 models x 3 sends, US$ 0.08) takes 2 resends from `gemini` and refuses the 3rd"""
        g = self.guarda()
        pendente = 2 * 3 * sum(M.pior_envio(g, ap) for ap in TABELA)
        self.assertAlmostEqual(pendente, 0.069888, places=9)
        orc = M.Orcamento(g.livro, 0.08, pendente=pendente)
        orc.inicio()
        pior = M.pior_envio(g, "gemini")

        def gastar(usd):  # a send at the worst price, as the ledger counts a failed one
            linhas = g.livro.linhas()
            g.livro.sob_trava(lambda e: e({"t": "x", "id": f"z{len(linhas)}", "estado": "falhou", "usd_est": usd}))

        aceitos = 0
        for _ in range(3):
            if orc.cabe(pior):
                gastar(pior)
                aceitos += 1
        self.assertEqual(aceitos, 2)
        # the same rule inside a gemini send: a 429 whose resend does not fit leaves the question without provider
        envio = Envio((429, {}), ok_openai(bloco("x")))
        m = M.ModeloReal("gemini", g, orc, lambda: self.chave, envio, esperar=self.esperas.append)
        with self.assertRaises(M.SemProvedor):
            m.pedir(TOTAL)
        self.assertEqual(len(envio.chamadas), 1)
        with self.assertRaises(gasto.GastoError):
            M.Orcamento(g.livro, 0.08, pendente=pendente).inicio()

    def test_SB40_duas_copias_com_o_mesmo_livro(self):
        """T-SB-40: two copies at once with the same ledger: the lock makes the ceiling hold for both"""
        g1, g2 = self.guarda(), self.guarda()
        pior = M.pior_envio(g1, "gemini")
        self.livro.write_text(json.dumps({"t": "x", "id": "c0001", "estado": "fechada", "usd_real": 0.80 - 1.5 * pior}) + "\n", encoding="utf-8")
        tok = 5000
        resultados, barreira = [], threading.Barrier(2)

        def um(g):
            barreira.wait()
            try:
                g.reservar_agente("gemini-3.1-flash-lite", tok, 2000)
                resultados.append("ok")
            except gasto.GastoError:
                resultados.append("recusada")

        ts = [threading.Thread(target=um, args=(g,)) for g in (g1, g2)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(sorted(resultados), ["ok", "recusada"])
        self.assertLessEqual(gasto.Livro(self.livro).gasto(), 0.80 + 1e-12)

    def test_SB41_ctrl_c_no_envio_deixa_a_reserva_contando(self):
        """T-SB-41: Ctrl+C during a send exits 130 and the open reservation still counts in the ledger"""
        exigir_sandbox(self)
        arq = self.dir / "chave"
        arq.write_text(self.chave, encoding="utf-8")

        def interrompe(n):
            raise KeyboardInterrupt

        envio = Envio(ok_openai("x"), antes=interrompe)
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(M, "enviador", lambda: envio), mock.patch.dict(os.environ, {"AGENTE_CHAVE_DEEPSEEK_ARQUIVO": str(arq)}), \
                mock.patch.object(gasto, "hoje_sp", lambda: HOJE):
            rc = agente_dados.main([TOTAL, "--modelo", "deepseek", "--livro", str(self.livro), "--precos", str(self.precos)], out, err)
        self.assertEqual(rc, 130)
        linhas = gasto.Livro(self.livro).linhas()
        self.assertEqual(linhas[-1]["estado"], "reservada")
        self.assertGreater(gasto.Livro(self.livro).gasto(), 0)
        self.assertAlmostEqual(gasto.Livro(self.livro).gasto(), linhas[-1]["usd_est"], places=12)


if __name__ == "__main__":
    unittest.main()
