"""Reasoning, second slice: the round with the 2 efforts and its table, with fake senders, fictitious prices and a
virtual clock (no paid call, no network)."""
import hashlib, io, json, os, re, socket, unittest
from pathlib import Path
from unittest import mock
import comparar_modelos, gasto, modelos_agente
from tests.apoio_sandbox import exigir_sandbox
from tests.test_sb_s4 import GASTO, HOJE, OPERACAO, PRECOS, Base, Envio, Relogio, certo, pergunta_do, rodar_falso, tabela_precos

M, C = modelos_agente, comparar_modelos
# 8a9f2a7, the SB48 scenario (every answer right, 20 questions, commit read as "fixo"): comparacao.md and the results
# lines without the measured `segundos`
BASE_MD_8A9F2A7 = "e9145c7e97a3c4e391def21cc2746ae4d7ecb2e07585bf4d22a36a9f1fa4f818"
BASE_LINHAS_8A9F2A7 = "815358dba4d5a97169b9c2217a83f222887992b77b7420e30a732fa3bf7f3fc4"


def esforco_do(corpo):
    if "output_config" in corpo:
        return corpo["output_config"]["effort"]
    return corpo["reasoning"]["effort"] if "reasoning" in corpo else corpo["reasoning_effort"]


def certo_esforco(perguntas, relogio=None, saida=None):
    """Right answers with a reasoning count in each provider's shape; `saida(ap, esforco, qid)` sets the output."""
    por = {q["pergunta"]: q for q in perguntas}

    def r(n, corpo):
        q = por[pergunta_do(corpo)]
        esf = esforco_do(corpo)
        texto = "```python\nVALOR " + json.dumps(q["esperado"]) + "\n```"
        out = saida(corpo, esf, q["id"]) if saida else (100 if esf == "low" else 300)
        if relogio:
            relogio.esperar(1.0 if esf == "low" else 2.0)
        if "system" in corpo:
            return 200, {"content": [{"type": "text", "text": texto}], "stop_reason": "end_turn",
                         "usage": {"input_tokens": 300, "cache_read_input_tokens": 2700, "cache_creation_input_tokens": 0,
                                   "output_tokens": out, "output_tokens_details": {"thinking_tokens": out // 2}}}
        return 200, {"choices": [{"message": {"content": texto}, "finish_reason": "stop"}],
                     "usage": {"prompt_tokens": 3000, "completion_tokens": out, "prompt_tokens_details": {"cached_tokens": 2700},
                               "completion_tokens_details": {"reasoning_tokens": out // 2}}}
    return r


class BaseEsforco(Base):
    def rodada_esforco(self, envios, perguntas=None, relogio=None, feitos=None, tetos=None, pendente=None):
        g = self.guarda()
        relogio = relogio or Relogio()
        perguntas = perguntas or self.perguntas["perguntas"]
        orc = C.orcamento(g.livro, tetos or [(M.TETO_USD, 0.0)], pendente=pendente or 0.0)
        from datetime import datetime, timezone
        modelos = C.montar_modelos_esforco(g, orc, {ap: (lambda: "falsa") for ap in M.APELIDOS}, envios, relogio=relogio,
                                           esperar=relogio.esperar, agora=lambda: datetime(2026, 12, 26, 12, tzinfo=timezone.utc))
        self.saida.mkdir(exist_ok=True)
        r = C.RodadaEsforco(perguntas, modelos, g, orc, self.saida / "resultados.jsonl", GASTO, OPERACAO, rodar=rodar_falso,
                            relogio=relogio, feitos=feitos)
        return r.correr(), r

    def _main(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(gasto, "hoje_sp", lambda: HOJE):
            rc = C.main(list(argv), out, err)
        return rc, out.getvalue(), err.getvalue()


class TestGastoEsforco(BaseEsforco):
    def _rodar_main(self, rodada, saida, precos=None):
        arq = self.dir / "chave"
        arq.write_text("falsa\n", encoding="utf-8")
        env = {M.variavel_chave(ap): str(arq) for ap in M.APELIDOS}
        perguntas = self.perguntas["fumaca" if rodada == "fumaca" else "perguntas"]
        envio = Envio(certo_esforco(perguntas))
        rel = Relogio()
        with mock.patch.object(M, "enviador", lambda: envio), mock.patch.dict(os.environ, env), \
                mock.patch.object(C, "rodar_codigo", rodar_falso), mock.patch.object(C, "_relogio", rel), \
                mock.patch.object(C, "_esperar", rel.esperar):
            rc, out, err = self._main("--comparar-esforco", "--rodada", rodada, "--precos", str(precos or self.precos),
                                      "--livro", str(self.livro), "--saida", str(saida))
        return rc, err, len(envio.chamadas)

    def caso_RC11_teto_antes_do_primeiro_envio(self):
        """T-RC-11: before the 1st send, code 4 if the worst case of what is left passes US$ 0.08 in the smoke round, or the ledger plus the worst case passes US$ 0.80; the worst case is 1 send at 4,000 tokens per open model, effort and question"""
        exigir_sandbox(self)
        g = self.guarda()
        um = sum(M.pior_envio(g, ap, 4000) for ap in M.APELIDOS)
        self.assertAlmostEqual(um, 0.018656, places=9)
        pend_fumaca, pend_completa = 2 * 2 * um, 20 * 2 * um

        def livro(usd):
            self.livro.write_text(json.dumps({"t": "x", "id": "c0001", "estado": "fechada", "usd_real": usd}) + "\n", encoding="utf-8")
        for rodada, ja, rc_esperado, n in (("fumaca", 0.80 - pend_fumaca + 0.0001, 4, 0), ("completa", 0.80 - pend_completa + 0.0001, 4, 0),
                                           ("completa", 0.80 - pend_completa - 0.0001, 0, 200), ("fumaca", 0.0, 0, 20)):
            with self.subTest(rodada=rodada, ja=ja):
                livro(ja)
                rc, err, envios = self._rodar_main(rodada, self.dir / f"r-{rodada}-{ja}")
                self.assertEqual((rc, envios), (rc_esperado, n), err)
                if rc == 4:
                    self.assertIn("teto de gasto", err)
        # smoke cap: prices 10% higher give a worst case of US$ 0.0821 for 20 sends, above 0.08
        caro = tabela_precos()
        for p in caro["modelos"].values():
            for k in ("usd_1m_entrada", "usd_1m_saida", "usd_1m_cache_lido", "usd_1m_cache_gravado"):
                p[k] = p[k] * 1.1
        arq = self.dir / "precos-caros.json"
        arq.write_text(json.dumps(caro), encoding="utf-8")
        livro(0.0)
        rc, err, envios = self._rodar_main("fumaca", self.dir / "r-caro", precos=arq)
        self.assertEqual((rc, envios), (4, 0), err)
        self.assertIn("0.08", err)

    def caso_RC12_reenvio_so_se_couber(self):
        """T-RC-12: a 429 or 5xx gets at most 1 resend, and only if the resend at the 4,000-token worst case fits the cap with all that is left"""
        perguntas = self.perguntas["fumaca"]
        g = self.guarda()
        p4, p2 = M.pior_envio(g, "luna", 4000), M.pior_envio(g, "luna")
        ok = certo_esforco(perguntas)
        for respostas, n, falha in (([(429, {}), None], 2, False), ([(503, {}), (503, {})], 2, True), ([(429, {}), (429, {}), None], 2, True)):
            with self.subTest(respostas=respostas):
                self.livro.unlink(missing_ok=True)
                fila = list(respostas)
                envio = Envio(lambda k, c: fila[k - 1] if k <= len(fila) and fila[k - 1] else ok(k, c))
                orc = M.Orcamento(self.guarda().livro, M.TETO_USD, pendente=p4)
                m = M.ModeloReal("luna", self.guarda(), orc, lambda: "falsa", envio, esperar=lambda s: None, esforco="medium", limite=4000)
                if falha:
                    with self.assertRaises(M.SemProvedor):
                        m.pedir(perguntas[0]["pergunta"])
                else:
                    m.pedir(perguntas[0]["pergunta"])
                self.assertEqual(len(envio.chamadas), n)
        # a resend that fits at 2,000 tokens but not at 4,000 is not made
        self.livro.unlink(missing_ok=True)
        envio = Envio(lambda k, c: (429, {}) if k == 1 else ok(k, c))
        orc = M.Orcamento(self.guarda().livro, 0.0, pendente=0.0)
        est = None

        def teto():  # ledger after the failed send + this resend at the 2,000 worst case fits; at 4,000 it does not
            return gasto.Livro(self.livro).gasto() + (p2 + p4) / 2
        orc.cabe = lambda usd: gasto.Livro(self.livro).gasto() + usd <= teto() + 1e-12
        m = M.ModeloReal("luna", self.guarda(), orc, lambda: "falsa", envio, esperar=lambda s: None, esforco="medium", limite=4000)
        with self.assertRaises(M.SemProvedor):
            m.pedir(perguntas[0]["pergunta"])
        self.assertEqual(len(envio.chamadas), 1)

    def caso_RC13_envio_acima_do_pior_caso_para_antes_do_seguinte(self):
        """T-RC-13: a send that costs more than the worst case of 1 send of its model stops the round with code 4 before the next send"""
        perguntas = self.perguntas["perguntas"][:2]
        envios = {ap: Envio(certo_esforco(perguntas)) for ap in M.APELIDOS}

        def caro(n, corpo):  # the gemini shape with the reasoning only in the total: 4,900 billed at the output price
            st, r = certo_esforco(perguntas)(n, corpo)
            if n == 2:
                r["usage"] = {"prompt_tokens": 3000, "completion_tokens": 100, "total_tokens": 7900}
            return st, r
        envios["gemini"] = Envio(caro)
        rc, r = self.rodada_esforco(envios, perguntas)
        self.assertEqual(rc, 4)
        self.assertEqual(len(envios["gemini"].chamadas), 2)
        self.assertEqual(len(envios["gpt-oss"].chamadas), 0)
        self.assertIn("pior caso", r.parada)
        self.assertEqual(r.linhas[-1]["modelo"], "gemini")  # the costly answer is written before stopping
        self.assertGreater(r.linhas[-1]["usd"], M.pior_envio(self.guarda(), "gemini", 4000))
        # control: a send at the worst case does not stop
        envios = {ap: Envio(certo_esforco(perguntas, saida=lambda c, e, q: 4000)) for ap in M.APELIDOS}
        (self.saida / "resultados.jsonl").unlink()
        self.livro.unlink()
        rc, r = self.rodada_esforco(envios, perguntas)
        self.assertEqual(rc, 0, r.parada)


class TestEnsaioEsforco(BaseEsforco):
    def caso_RC14_ensaio_com_200_envios_falsos(self):
        """T-RC-14: `--ensaio --comparar-esforco` exits 0 with 200 fake sends and 0 connections, with at least 1 case of each: reasoning informed, computed, not informed, informed 0, cut answer and empty answer; the table carries `ENSAIO`"""
        exigir_sandbox(self)
        out, err = io.StringIO(), io.StringIO()

        def rede(*a, **k):
            raise AssertionError("conexão de rede no ensaio")
        with mock.patch.object(M, "enviador", lambda: self.fail("enviador real")), mock.patch.dict(os.environ, {}, clear=True), \
                mock.patch.object(socket.socket, "connect", rede), mock.patch.object(socket, "create_connection", rede):
            rc = C.main(["--ensaio", "--comparar-esforco", "--saida", str(self.saida)], out, err)
        self.assertEqual(rc, 0, err.getvalue())
        self.assertEqual(out.getvalue().splitlines()[0], "ENSAIO: nenhum modelo real")
        linhas = [json.loads(l) for l in (self.saida / "resultados.jsonl").read_text().splitlines()]
        self.assertEqual(len(linhas), 200)
        self.assertEqual(sum(l["envios"] for l in linhas), 200)
        livro = [json.loads(l) for l in (self.saida / "gasto-ensaio.jsonl").read_text().splitlines() if l.strip()]
        self.assertEqual(len({l["id"] for l in livro}), 200)
        origens = {(l["origem_raciocinio"], l["raciocinio"] == 0) for l in linhas if l["parada"] is not None}
        for caso in (("informado", False), ("calculado", False), (None, False), ("informado", True)):
            self.assertIn(caso, origens)
        cortadas = [l for l in linhas if l["cortada"]]
        self.assertGreaterEqual(len(cortadas), 1)
        self.assertTrue(all(l["estado"] == "cortada" and l["parada"] in M.CORTE for l in cortadas))
        self.assertGreaterEqual(sum(l["vazia"] for l in linhas), 1)
        self.assertTrue(all(l["bytes_visiveis"] == 0 and l["estado"] == "errada" for l in linhas if l["vazia"]))
        self.assertTrue(all(l["segundos_envio"] is not None for l in linhas))
        md = (self.saida / "comparacao.md").read_text(encoding="utf-8")
        self.assertEqual(md.splitlines()[0], "ENSAIO: nenhum modelo real")
        self.assertIn("ENSAIO", md)
        self.assertEqual(json.loads((self.saida / "rodada.json").read_text())["limite_saida"], 4000)


def linha(ap, esf, qid, estado="certa", saida=100, usd=0.001, seg=1.0, rac=40, origem="informado", byt=200, entrada=1000):
    return {"modelo": ap, "esforco": esf, "id": qid, "concluida": estado not in ("sem provedor", "parado"), "estado": estado,
            "valor": None, "tentativas": 1, "primeira": estado == "certa", "envios": 1, "entrada": entrada, "cache_lido": 0,
            "cache_gravado": 0, "saida": saida, "usd": usd, "segundos": seg + 1, "raciocinio": rac, "origem_raciocinio": origem,
            "parada": "length" if estado == "cortada" else "stop", "bytes_visiveis": byt, "segundos_envio": seg,
            "cortada": estado == "cortada", "vazia": byt == 0}


class TestTabelaEsforco(BaseEsforco):
    def setUp(self):
        super().setUp()
        self.p20 = self.perguntas["perguntas"]
        self.ids = [q["id"] for q in self.p20]

    def cenario(self):
        L = []
        for i, q in enumerate(self.ids):
            for ap in M.APELIDOS:
                L.append(linha(ap, "low", q))
            # deepseek: medium spends more in 15 of 20, less in 5
            L.append(linha("deepseek", "medium", q, saida=300 if i < 15 else 50, usd=0.003 if i < 15 else 0.0005, seg=2.0, rac=None, origem=None))
            # luna: medium more in 14, less in 6
            L.append(linha("luna", "medium", q, saida=200 if i < 14 else 80, usd=0.002 if i < 14 else 0.0008, seg=1.0, rac=150 if i < 14 else 40))
            # haiku: the same output, 1 answer cut, 1 empty
            est = "cortada" if q == "g03" else "errada" if q == "g04" else "certa"
            L.append(linha("haiku", "medium", q, estado=est, saida=4000 if est == "cortada" else 100, rac=0, byt=0 if q == "g04" else 200))
            L.append(linha("gemini", "medium", q, rac=60, origem="calculado", estado="errada" if q in ("g01", "g02") else "certa"))
            L.append(linha("gpt-oss", "medium", q, estado="sem provedor" if q == "l10" else "certa"))
        return L

    def md(self, linhas):
        return C.comparacao_esforco(linhas, self.p20, rodada="completa", ids={ap: M.MODELOS[ap][0] for ap in M.APELIDOS},
                                    sha_perguntas=self.perguntas["sha256"], ensaio=False, hoje=HOJE)

    def tabela(self, md, inicio):
        ls = md.splitlines()
        i = next(k for k, l in enumerate(ls) if l.startswith(inicio))
        out = []
        for l in ls[i + 2:]:
            if not l.startswith("|"):
                break
            out.append([c.strip() for c in l.strip("|").split("|")])
        return ls[i], out


if __name__ == "__main__":
    unittest.main()
