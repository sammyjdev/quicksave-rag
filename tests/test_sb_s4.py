"""Data agent, fourth slice: the 20-question comparison, run as a rehearsal with fake senders (no paid call, no network)."""
import csv, fcntl, hashlib, io, json, math, os, re, statistics, tempfile, unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock
import agente_dados, comparar_modelos, gasto, modelos_agente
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


def ultimas():
    u = {}
    for l in livro():
        u[l["id"]] = l
    return u


def custo(l):
    return l.get("usd_real", 0.0) if l["estado"] == "fechada" else l.get("usd_est", 0.0) if l["estado"] in ("falhou", "reservada") else 0.0


def leituras():
    return list(csv.DictReader(io.StringIO(OPERACAO.decode())))


def col(nome, tipo=float):
    return [(r["data"], tipo(r[nome])) for r in leituras()]


ESPERADOS = {
    "g01": lambda: sum(custo(l) for l in ultimas().values()),
    "g02": lambda: sum(custo(l) for l in ultimas().values() if l.get("comando") == "avaliar"),
    "g03": lambda: sum(custo(l) for l in ultimas().values() if l.get("slice") == "S4"),
    "g04": lambda: sum(1 for l in ultimas().values() if l["estado"] == "recusada"),
    "g05": lambda: sum(1 for l in ultimas().values() if l["estado"] == "fechada"),
    "g06": lambda: max({l.get("modelo") for l in ultimas().values() if l.get("modelo")},
                       key=lambda m: sum(custo(l) for l in ultimas().values() if l.get("modelo") == m)),
    "g07": lambda: sum(l["tokens_api"] for l in ultimas().values() if l["estado"] == "fechada"),
    "g08": lambda: sorted(i for i, l in ultimas().items() if l["estado"] == "reservada"),
    "g09": lambda: len(ultimas()),
    "g10": lambda: None,
    "l01": lambda: sum(1 for _, v in col("memoria_disponivel_pct") if v < 30),
    "l02": lambda: sum(v for _, v in col("turno_parado_min")),
    "l03": lambda: max(col("turno_parado_min"), key=lambda x: x[1])[0],
    "l04": lambda: sum(v for _, v in col("oom_kill", int)),
    "l05": lambda: [d for d, v in col("inicios_servico", int) if v > 0],
    "l06": lambda: min(v for _, v in col("memoria_disponivel_pct")),
    "l07": lambda: statistics.mean(v for _, v in col("cpu_some_avg60")),
    "l08": lambda: sum(1 for _, v in col("cpu_some_avg60") if v > 2),
    "l09": lambda: max(col("memoria_disponivel_pct"), key=lambda x: x[1])[0],
    "l10": lambda: None,
    "f01": lambda: len(livro()),
    "f02": lambda: len(leituras()),
}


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


class TestPerguntas(Base):
    def test_SB42_vinte_perguntas_com_esperado_recalculado(self):
        """T-SB-42: the file has 20 questions (10 on spending, 10 on readings, 2 with no answer in the data) and 2 smoke questions outside the proof; each `esperado` equals the value recomputed here without a model"""
        p = self.perguntas
        self.assertEqual(len(p["perguntas"]), 20)
        self.assertEqual(sum(q["grupo"] == "gasto" for q in p["perguntas"]), 10)
        self.assertEqual(sum(q["grupo"] == "leituras" for q in p["perguntas"]), 10)
        self.assertEqual(sum(q["esperado"] is None for q in p["perguntas"]), 2)
        self.assertEqual(len(p["fumaca"]), 2)
        self.assertFalse({q["pergunta"] for q in p["fumaca"]} & {q["pergunta"] for q in p["perguntas"]})
        self.assertEqual(len({q["id"] for q in p["perguntas"] + p["fumaca"]}), 22)
        for q in p["perguntas"] + p["fumaca"]:
            with self.subTest(q["id"]):
                calc = ESPERADOS[q["id"]]()
                self.assertTrue(C.nota(q, calc), (q["esperado"], calc))
                if isinstance(calc, float):
                    self.assertLessEqual(abs(calc - q["esperado"]), q["tolerancia"])
                self.assertTrue(len(q["pergunta"]) <= agente_dados.PERGUNTA_MAX_CHARS)
        self.assertEqual(p["sha256"], hashlib.sha256((RAIZ / "exemplos" / "perguntas-agente.json").read_bytes()).hexdigest())

    def test_SB43_nota_certo_ou_errado(self):
        """T-SB-43: a number within the written tolerance, a text without case difference, a list without order unless stated, `null` only with `null`"""
        q = {"esperado": 0.039, "tolerancia": 0.00005}
        self.assertTrue(C.nota(q, 0.03904))
        self.assertFalse(C.nota(q, 0.0391))
        self.assertFalse(C.nota(q, "0.039"))
        self.assertFalse(C.nota(q, None))
        self.assertFalse(C.nota(q, True))
        self.assertTrue(C.nota({"esperado": 3, "tolerancia": 0}, 3))
        self.assertTrue(C.nota({"esperado": 3, "tolerancia": 0}, 3.0))
        self.assertFalse(C.nota({"esperado": 3, "tolerancia": 0}, 4))
        self.assertTrue(C.nota({"esperado": "exemplo/reranker"}, "Exemplo/Reranker"))
        self.assertFalse(C.nota({"esperado": "exemplo/reranker"}, "exemplo/reranker "))
        self.assertTrue(C.nota({"esperado": ["a", "b"]}, ["B", "a"]))
        self.assertFalse(C.nota({"esperado": ["a", "b"], "ordem": True}, ["b", "a"]))
        self.assertFalse(C.nota({"esperado": ["a", "b"]}, ["a", "a"]))
        self.assertFalse(C.nota({"esperado": ["a", "b"]}, ["a"]))
        self.assertTrue(C.nota({"esperado": None}, None))
        self.assertFalse(C.nota({"esperado": None}, 0))
        self.assertFalse(C.nota({"esperado": None}, []))

    def test_SB44_vencedor_acerta_mais_e_empate_vai_ao_menor_custo(self):
        """T-SB-44: the winner gets the most right; a tie goes to the lower ledger cost; the same cost in 6 places gives both"""
        def p(*linhas):
            return {ap: {"acertos": a, "usd": u, "concluidas": 20} for ap, a, u in linhas}
        self.assertEqual(C.vencedor(p(("a", 18, 0.02), ("b", 18, 0.01)), 20), ["b"])
        self.assertEqual(C.vencedor(p(("a", 18, 0.02), ("b", 18, 0.01), ("c", 19, 0.05)), 20), ["c"])
        self.assertEqual(C.vencedor(p(("a", 18, 0.0100001), ("b", 18, 0.0100004)), 20), ["a", "b"])
        self.assertEqual(C.vencedor(p(("a", 18, 0.010001), ("b", 18, 0.010002)), 20), ["a"])

    def test_SB45_rodada_incompleta_sem_vencedor(self):
        """T-SB-45: a model without the 20 questions concluded gives `sem vencedor: rodada incompleta` with its name and count; 3 failed attempts count as wrong and concluded"""
        placar = {"a": {"acertos": 20, "usd": 0.01, "concluidas": 20}, "b": {"acertos": 5, "usd": 0.01, "concluidas": 12}}
        self.assertIsNone(C.vencedor(placar, 20))
        self.assertIn("sem vencedor: rodada incompleta (b: 12 de 20 concluídas)", C.linha_vencedor(placar, 20))
        # a model whose code never runs: 3 attempts each, wrong and concluded
        perguntas = self.perguntas["perguntas"][:2]
        envios = {ap: Envio(certo(perguntas)) for ap in M.APELIDOS}
        envios["luna"] = Envio(lambda n, c: (200, {"choices": [{"message": {"content": "```python\nx\n```"}}], "usage": {}}))
        rc, r = self.rodada(envios, perguntas)
        self.assertEqual(rc, 0)
        luna = [l for l in r.linhas if l["modelo"] == "luna"]
        self.assertEqual([(l["concluida"], l["estado"], l["tentativas"]) for l in luna], [(True, "errada", 3)] * 2)
        self.assertEqual(len(envios["luna"].chamadas), 6)
        self.assertEqual(C.placar(r.linhas)["luna"]["concluidas"], 2)


class TestOrdem(Base):
    def test_SB46_ordem_intervalo_do_gpt_oss_e_3_sem_provedor(self):
        """T-SB-46: 1 model at a time, from the lowest to the highest worst price, `gpt-oss` last, at least 60 s between the starts of 2 sends to it; 3 questions in a row without provider pass to the next model"""
        self.assertEqual(C.ordem_modelos(self.guarda()), ["deepseek", "luna", "haiku", "gemini", "gpt-oss"])
        rel = Relogio()
        perguntas = self.perguntas["perguntas"][:5]
        envios = {ap: Envio(certo(perguntas), relogio=rel) for ap in M.APELIDOS}
        envios["deepseek"] = Envio(lambda n, c: (0, {}), relogio=rel)
        rc, r = self.rodada(envios, perguntas, relogio=rel)
        self.assertEqual([l["modelo"] for l in r.linhas][-5:], ["gpt-oss"] * 5)
        ordem = []
        for l in r.linhas:
            if l["modelo"] not in ordem:
                ordem.append(l["modelo"])
        self.assertEqual(ordem, ["deepseek", "luna", "haiku", "gemini", "gpt-oss"])
        ini = envios["gpt-oss"].inicios
        self.assertEqual(len(ini), 5)
        self.assertTrue(all(b - a >= 60 for a, b in zip(ini, ini[1:])), ini)
        self.assertLess(min(b - a for a, b in zip(envios["luna"].inicios, envios["luna"].inicios[1:])), 60)  # control: no wait for others
        self.assertEqual(len(envios["deepseek"].chamadas), 3)  # 3 in a row without provider: next model
        self.assertEqual([l["estado"] for l in r.linhas if l["modelo"] == "deepseek"], ["sem provedor"] * 3)
        self.assertEqual(rc, 5)
        self.assertIn("deepseek: 0 de 5 concluídas", C.linha_vencedor(C.placar(r.linhas), 5))

    def test_SB47_limite_do_dia_do_gpt_oss(self):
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
    def test_SB48_comparacao_traz_campos_e_frases(self):
        """T-SB-48: `comparacao.md` has per model the right answers, right at the 1st attempt, sends, input tokens, cache read and written, output, US$ and median time; and date, ids, effort, sha256 of questions and prefix, commit and the fixed phrases"""
        perguntas = self.perguntas["perguntas"]
        envios = {ap: Envio(certo(perguntas)) for ap in M.APELIDOS}
        rc, r = self.rodada(envios, perguntas)
        self.assertEqual(rc, 0)
        md = C.comparacao(r.linhas, perguntas, rodada="completa", ids={ap: M.MODELOS[ap][0] for ap in M.APELIDOS},
                          sha_perguntas=self.perguntas["sha256"], ensaio=False, hoje=HOJE)
        cab = next(l for l in md.splitlines() if l.startswith("| modelo"))
        for campo in ("acertos", "acertos na 1ª tentativa", "envios", "tokens de entrada", "cache lido", "cache gravado", "saída", "US$", "tempo mediano"):
            self.assertIn(campo, cab)
        for frase in ("1 rodada de 20 perguntas", "custo do livro, não é a conta do provedor", "esforço: low", HOJE,
                      "diferença menor que 6 perguntas não separa dois modelos", "6 a 0 dá 0,031", "5 a 0 dá 0,063",
                      "sha256 das perguntas: " + self.perguntas["sha256"],
                      "sha256 do prefixo: " + hashlib.sha256(M.PREFIXO.encode()).hexdigest(), "commit: "):
            self.assertIn(frase, md)
        for ap in M.APELIDOS:
            self.assertIn(M.MODELOS[ap][0], md)
            linha = next(l for l in md.splitlines() if l.startswith(f"| {ap} |"))
            gravado = "0" if ap == "haiku" else "não informado"
            self.assertIn(f"| 20 | 20 | 20 | 60000 | 54000 | {gravado} | 2000 |", linha)
        self.assertIn("vencedor: deepseek", md)  # all 20 right: the lowest ledger cost wins
        self.assertFalse(md.startswith("ENSAIO"))
        self.assertNotIn("falsa", md)


class TestEnsaio(Base):
    def test_SB49_ensaio_num_clone_limpo(self):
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

    def test_SB50_resultados_por_linha_trava_e_continuar(self):
        """T-SB-50: results are written 1 line per question and model as each ends; a folder with results without `--continuar`, or with another copy running, exits 2; `--continuar` skips what is concluded and refuses with 2 when questions, prefix or models changed"""
        perguntas = self.perguntas["perguntas"][:3]
        vistos = []

        def conta(n, corpo):  # each send sees the results already written
            arq = self.saida / "resultados.jsonl"
            vistos.append(len(arq.read_text().splitlines()) if arq.exists() else 0)
            return certo(perguntas)(n, corpo)
        envios = {ap: Envio(conta) for ap in M.APELIDOS}
        rc, r = self.rodada(envios, perguntas)
        self.assertEqual(vistos, list(range(15)))
        self.assertEqual(len((self.saida / "resultados.jsonl").read_text().splitlines()), 15)
        # --continuar: what is concluded is skipped
        feitos = C.feitos(self.saida / "resultados.jsonl")
        envios = {ap: Envio(certo(perguntas)) for ap in M.APELIDOS}
        rc, r = self.rodada(envios, perguntas, feitos=feitos)
        self.assertEqual(sum(len(e.chamadas) for e in envios.values()), 0)
        # main: existing results without --continuar, a lock held by another copy, a changed question set
        base = ("--rodada", "fumaca", "--precos", str(self.precos), "--livro", str(self.livro), "--saida", str(self.saida))
        rc, out, err = self._main(*base)
        self.assertEqual(rc, 2)
        self.assertIn("--continuar", err)
        with open(self.saida / ".trava", "a") as f:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            rc, out, err = self._main(*base, "--continuar")
        self.assertEqual(rc, 2)
        self.assertIn("outra cópia", err)
        info = {"rodada": "fumaca", "perguntas_sha256": "0" * 64, "prefixo_sha256": hashlib.sha256(M.PREFIXO.encode()).hexdigest(),
                "modelos": {ap: M.MODELOS[ap][0] for ap in M.APELIDOS}, "livro_inicio": 0.0}
        for troca in ({}, {"prefixo_sha256": "1" * 64, "perguntas_sha256": self.perguntas["sha256"]},
                      {"perguntas_sha256": self.perguntas["sha256"], "modelos": {"deepseek": "outro"}}):
            (self.saida / "rodada.json").write_text(json.dumps({**info, **troca}), encoding="utf-8")
            rc, out, err = self._main(*base, "--continuar")
            self.assertEqual(rc, 2, troca)
            self.assertIn("mudaram", err)

    def test_SB51_teto_da_fumaca_e_do_livro_antes_de_enviar(self):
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
