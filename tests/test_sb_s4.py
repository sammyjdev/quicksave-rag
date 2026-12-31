"""Data agent, fourth slice: the 20-question comparison, run as a rehearsal with fake senders (no paid call, no network)."""
import csv, io, json, os, re, tempfile, unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock
import comparar_modelos, gasto, modelos_agente
from tests.apoio_sandbox import RAIZ, exigir_sandbox

M, C = modelos_agente, comparar_modelos
HOJE = "2026-12-26"
GASTO = (RAIZ / "exemplos" / "gasto-ficticio.jsonl").read_bytes()
OPERACAO = (RAIZ / "exemplos" / "operacao-ficticia.csv").read_bytes()
PRECOS = {  # nickname: (in, out, cache read, cache write, write origin); public prices, read on the date and at the source beside each line
    "deepseek": (0.098, 0.294, 0.0029, 0.098, "cobrado como entrada"),  # 2026-12-26, https://deepinfra.com/pricing, https://docs.deepinfra.com/chat/prompt-cache-retention.md
    "luna": (0.10, 0.50, 0.01, 0.125, "lido"),  # 2026-12-26, openrouter.ai
    "haiku": (0.10, 0.50, 0.01, 0.125, "lido"),  # 2026-12-26, platform.claude.com
    "gpt-oss": (0.33, 0.71, 0.165, 0.33, "cobrado como entrada"),  # 2026-12-26, https://console.groq.com/docs/prompt-caching, https://console.groq.com/docs/rate-limits
    "gemini": (0.25, 1.50, 0.025, 0.25, "cobrado como entrada"),  # 2026-12-26, https://ai.google.dev/gemini-api/docs/pricing, https://ai.google.dev/gemini-api/docs/caching
}


def tabela_precos(hoje=HOJE):
    return {"modelos": {M.MODELOS[ap][0]: {"acessado_em": hoje, "usd_1m_entrada": pi, "usd_1m_saida": po, "usd_1m_cache_lido": pl,
                                           "usd_1m_cache_gravado": pg, "origem_cache_lido": "lido", "origem_cache_gravado": og}
                        for ap, (pi, po, pl, pg, og) in PRECOS.items()}}


# --- expected values, written without a model -----------------------------------------------------------------------
def livro():
    return [json.loads(l) for l in GASTO.decode().splitlines() if l.strip()]


def leituras():
    return list(csv.DictReader(io.StringIO(OPERACAO.decode())))


class Envio:
    """Fake sender: answers each request with the function `resposta(n, corpo)`; records each call and the clock."""

    def __init__(self, resposta, relogio=None):
        self.resposta, self.relogio, self.chamadas, self.inicios = resposta, relogio, [], []

    def __call__(self, url, cab, corpo, timeout):
        self.chamadas.append(corpo)
        if self.relogio:
            self.inicios.append(self.relogio())
        return self.resposta(len(self.chamadas), json.loads(corpo))


def pergunta_do(corpo):
    texto = corpo["messages"][-1]["content"]
    return re.match(r"Pergunta: (.*)\n", texto).group(1)


def certo(perguntas):
    """A sender whose code prints the expected value (the fake `rodar` reads it back)."""
    por = {q["pergunta"]: q for q in perguntas}

    def r(n, corpo):
        texto = "```python\nVALOR " + json.dumps(por[pergunta_do(corpo)]["esperado"]) + "\n```"
        if "system" in corpo:  # the Anthropic shape
            return 200, {"content": [{"type": "text", "text": texto}],
                         "usage": {"input_tokens": 300, "cache_read_input_tokens": 2700, "cache_creation_input_tokens": 0, "output_tokens": 100}}
        return 200, {"choices": [{"message": {"content": texto}}],
                     "usage": {"prompt_tokens": 3000, "completion_tokens": 100, "prompt_tokens_details": {"cached_tokens": 2700}}}
    return r


def rodar_falso(codigo, g, o):
    m = re.match(r"VALOR (.*)", codigo.strip())
    return {"ok": True, "valor": json.loads(m.group(1))} if m else {"ok": False, "motivo": "erro: NameError na linha 1", "erro": "NameError", "linha": 1}


class Relogio:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t

    def esperar(self, s):
        self.t += s


class Base(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = Path(d.name)
        self.livro = self.dir / "gasto-agente.jsonl"
        self.precos = self.dir / "precos-agente.json"
        self.precos.write_text(json.dumps(tabela_precos()), encoding="utf-8")
        self.saida = self.dir / "rodada"
        self.perguntas = C.carregar_perguntas()

    def guarda(self):
        return gasto.Guarda(self.livro, self.precos, "comparar-modelos", "completa", hoje=HOJE, limites=M.LIMITES)

    def rodada(self, envios, perguntas=None, relogio=None, agora=None, feitos=None, tetos=None):
        """A comparison with ModeloReal and fake senders; returns (code, Rodada)."""
        g = self.guarda()
        relogio = relogio or Relogio()
        perguntas = perguntas or self.perguntas["perguntas"]
        orc = C.orcamento(g.livro, tetos or [(M.TETO_USD, 0.0)])
        modelos = C.montar_modelos(g, orc, {ap: (lambda: "falsa") for ap in M.APELIDOS}, envios,
                                   relogio=relogio, esperar=relogio.esperar, agora=agora or (lambda: datetime(2026, 12, 26, 12, tzinfo=timezone.utc)))
        self.saida.mkdir(exist_ok=True)
        r = C.Rodada(perguntas, modelos, g, orc, self.saida / "resultados.jsonl", GASTO, OPERACAO, rodar=rodar_falso,
                     relogio=relogio, feitos=feitos)
        return r.correr(), r


class TestOrdem(Base):

    def caso_SB47_limite_do_dia_do_gpt_oss(self):
        """T-SB-47: when the next send to `gpt-oss` would pass 200,000 tokens or 100 sends in 24 h counted in the ledger, only it stops, exit 5, with the resume time 24 h after its last send"""
        mid = M.MODELOS["gpt-oss"][0]
        agora = datetime(2026, 12, 26, 12, tzinfo=timezone.utc)

        def encher(n, tokens, horas_atras=1):
            linhas = []
            for i in range(n):
                t = (agora - timedelta(hours=horas_atras, minutes=n - i)).strftime("%Y-%m-%dT%H:%M:%SZ")
                linhas.append({"t": t, "id": f"g{i:04d}", "modelo": mid, "estado": "fechada", "tokens_est": tokens, "tokens_api": tokens, "usd_real": 0.0})
            self.livro.write_text("".join(json.dumps(l) + "\n" for l in linhas), encoding="utf-8")
            return linhas[-1]["t"]
        perguntas = self.perguntas["perguntas"][:1]
        for n, tokens, sai in ((28, 7000, False), (27, 7000, True), (100, 10, False), (99, 10, True)):
            with self.subTest(n=n, tokens=tokens):
                ultimo = encher(n, tokens)
                envios = {ap: Envio(certo(perguntas)) for ap in M.APELIDOS}
                rc, r = self.rodada(envios, perguntas, agora=lambda: agora)
                self.assertEqual(len(envios["gpt-oss"].chamadas), 1 if sai else 0)
                self.assertEqual(len(envios["gemini"].chamadas), 1)  # the others run
                self.assertEqual(rc, 0 if sai else 5)
                if not sai:
                    volta = (datetime.strptime(ultimo, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc) + timedelta(hours=24))
                    self.assertIn(volta.strftime("%Y-%m-%dT%H:%M:%SZ"), r.parada)
                (self.saida / "resultados.jsonl").unlink(missing_ok=True)
        # sends older than 24 h do not count
        encher(28, 7000, horas_atras=25)
        envios = {ap: Envio(certo(perguntas)) for ap in M.APELIDOS}
        self.assertEqual(self.rodada(envios, perguntas, agora=lambda: agora)[0], 0)
        self.assertEqual(len(envios["gpt-oss"].chamadas), 1)


class TestRelatorio(Base):
    pass


class TestEnsaio(Base):
    def caso_SB49_ensaio_num_clone_limpo(self):
        """T-SB-49: `comparar-modelos --ensaio --saida <pasta>` uses 5 fake models and fictitious prices, opens 0 connections, exits 0 and writes `ENSAIO: nenhum modelo real` on the 1st line"""
        exigir_sandbox(self)
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(M, "enviador", lambda: self.fail("enviador real")), mock.patch.dict(os.environ, {}, clear=True):
            rc = C.main(["--ensaio", "--saida", str(self.saida)], out, err)
        self.assertEqual(rc, 0, err.getvalue())
        self.assertEqual(out.getvalue().splitlines()[0], "ENSAIO: nenhum modelo real")
        md = (self.saida / "comparacao.md").read_text(encoding="utf-8")
        self.assertEqual(md.splitlines()[0], "ENSAIO: nenhum modelo real")
        self.assertIn("1 rodada de 20 perguntas", md)
        linhas = [json.loads(l) for l in (self.saida / "resultados.jsonl").read_text().splitlines()]
        self.assertEqual(len(linhas), 100)
        p = C.placar(linhas)
        self.assertEqual(p["luna"]["acertos"], 20)  # the fake code of a model without planted errors gets all 20 right in the sandbox
        self.assertLess(p["luna"]["primeira"], 20)  # it needed a correction on some
        self.assertLess(p["gpt-oss"]["acertos"], 20)
        self.assertIn("vencedor: luna", md)
        self.assertFalse(any(k.startswith("AGENTE_CHAVE") for k in os.environ))
        livro = (self.saida / "gasto-ensaio.jsonl").read_text()
        self.assertIn("cache_lido", livro)


class TestResultados(Base):
    def _main(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(gasto, "hoje_sp", lambda: HOJE):
            rc = C.main(list(argv), out, err)
        return rc, out.getvalue(), err.getvalue()


    def caso_SB51_teto_da_fumaca_e_do_livro_antes_de_enviar(self):
        """T-SB-51: a real round sums the ledger and the worst case of all that is left, 3 sends per open question; above US$ 0.80 for the whole ledger or US$ 0.08 in the smoke round it exits 4 with 0 sends"""
        exigir_sandbox(self)
        arq = self.dir / "chave"
        arq.write_text("falsa\n", encoding="utf-8")
        env = {M.variavel_chave(ap): str(arq) for ap in M.APELIDOS}
        g = self.guarda()
        pend_fumaca = 2 * 3 * sum(M.pior_envio(g, ap) for ap in M.APELIDOS)
        pend_completa = 20 * 3 * sum(M.pior_envio(g, ap) for ap in M.APELIDOS)
        envio = Envio(certo(self.perguntas["fumaca"]))
        casos = (("fumaca", 0.80 - pend_fumaca + 0.001, 4), ("completa", 0.80 - pend_completa + 0.001, 4), ("fumaca", 0.0, 0))
        for rodada, ja, rc_esperado in casos:
            with self.subTest(rodada=rodada, ja=ja):
                envio.chamadas.clear()
                self.livro.write_text(json.dumps({"t": "x", "id": "c0001", "estado": "fechada", "usd_real": ja}) + "\n", encoding="utf-8")
                saida = self.dir / f"r-{rodada}-{ja}"
                rel = Relogio()  # the 60 s between sends to gpt-oss pass on a virtual clock
                with mock.patch.object(M, "enviador", lambda: envio), mock.patch.dict(os.environ, env), \
                        mock.patch.object(C, "rodar_codigo", rodar_falso), mock.patch.object(C, "_relogio", rel), \
                        mock.patch.object(C, "_esperar", rel.esperar):
                    rc, out, err = self._main("--rodada", rodada, "--precos", str(self.precos), "--livro", str(self.livro), "--saida", str(saida))
                self.assertEqual(rc, rc_esperado, err)
                self.assertEqual(len(envio.chamadas), 0 if rc_esperado == 4 else 10)
        # smoke cap: US$ 0.08 counted from the start of this smoke round, not the whole ledger
        o = C.orcamento(gasto.Livro(self.livro), [(0.80, 0.0), (0.08, 0.5)], pendente=0.07)
        self.livro.write_text(json.dumps({"t": "x", "id": "c0001", "estado": "fechada", "usd_real": 0.5}) + "\n", encoding="utf-8")
        o.inicio()
        self.livro.write_text(json.dumps({"t": "x", "id": "c0001", "estado": "fechada", "usd_real": 0.52}) + "\n", encoding="utf-8")
        with self.assertRaises(gasto.GastoError):
            o.inicio()
        # missing key: exit 2 naming the variable, 0 sends
        with mock.patch.object(M, "enviador", lambda: envio), mock.patch.dict(os.environ, {}, clear=True):
            rc, out, err = self._main("--rodada", "fumaca", "--precos", str(self.precos), "--livro", str(self.livro), "--saida", str(self.dir / "sem-chave"))
        self.assertEqual(rc, 2)
        self.assertIn("AGENTE_CHAVE_DEEPSEEK_ARQUIVO", err)


if __name__ == "__main__":
    unittest.main()
