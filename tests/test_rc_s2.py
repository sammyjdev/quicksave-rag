"""Reasoning, second slice: the round with the 2 efforts and its table, with fake senders, fictitious prices and a
virtual clock (no paid call, no network)."""
import hashlib, io, json, os, re, socket, unittest
from pathlib import Path
from unittest import mock
import comparar_modelos, gasto, modelos_agente
from tests.apoio_sandbox import RAIZ, exigir_sandbox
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


class TestRodadaEsforco(BaseEsforco):
    def test_RC08_cada_pergunta_em_low_e_medium_com_4000(self):
        """T-RC-08: each question once in `low` and once in `medium`, in each of the 5 models, with a 4,000-token limit: 20 sends in the smoke round and 200 in the full one; without the option the table is byte for byte the one of 8a9f2a7"""
        self.assertEqual((C.ESFORCOS, C.LIMITE_ESFORCO, C.TENTATIVAS_ESFORCO), (("low", "medium"), 4000, 1))
        for nome, n in (("fumaca", 20), ("perguntas", 200)):
            with self.subTest(nome):
                (self.saida / "resultados.jsonl").unlink(missing_ok=True)
                perguntas = self.perguntas[nome]
                envios = {ap: Envio(certo_esforco(perguntas)) for ap in M.APELIDOS}
                rc, r = self.rodada_esforco(envios, perguntas)
                self.assertEqual(rc, 0, r.parada)
                self.assertEqual(sum(len(e.chamadas) for e in envios.values()), n)
                self.assertEqual(len(r.linhas), n)
                for ap, e in envios.items():
                    corpos = [json.loads(c) for c in e.chamadas]
                    self.assertEqual({c["max_tokens"] for c in corpos}, {4000})
                    vistos = sorted((pergunta_do(c), esforco_do(c)) for c in corpos)
                    self.assertEqual(vistos, sorted((q["pergunta"], esf) for q in perguntas for esf in ("low", "medium")))
                l = r.linhas[0]
                for k in ("esforco", "raciocinio", "origem_raciocinio", "parada", "bytes_visiveis", "segundos_envio", "cortada", "vazia", "segundos"):
                    self.assertIn(k, l)
        # without the option: the old round, its lines and its table are those of 8a9f2a7
        (self.saida / "resultados.jsonl").unlink(missing_ok=True)
        self.livro.unlink(missing_ok=True)  # a fresh ledger: the 220 sends above count in gpt-oss's daily limit
        perguntas = self.perguntas["perguntas"]
        envios = {ap: Envio(certo(perguntas)) for ap in M.APELIDOS}
        rc, r = self.rodada(envios, perguntas)
        sem_tempo = [{k: v for k, v in l.items() if k != "segundos"} for l in r.linhas]
        self.assertEqual(hashlib.sha256(json.dumps(sem_tempo, sort_keys=True).encode()).hexdigest(), BASE_LINHAS_8A9F2A7)
        with mock.patch.object(C, "commit", lambda: "fixo"):
            md = C.comparacao(r.linhas, perguntas, rodada="completa", ids={ap: M.MODELOS[ap][0] for ap in M.APELIDOS},
                              sha_perguntas=self.perguntas["sha256"], ensaio=False, hoje=HOJE)
        self.assertEqual(hashlib.sha256(md.encode()).hexdigest(), BASE_MD_8A9F2A7)
        self.assertEqual({json.loads(c)["max_tokens"] for c in envios["luna"].chamadas}, {2000})

    def test_RC09_ordem_alterna_e_gpt_oss_por_ultimo(self):
        """T-RC-09: an odd question starts in `low` and an even one in `medium`; `gpt-oss` is last, with at least 60 s between its sends, across the 2 efforts"""
        perguntas = self.perguntas["perguntas"][:4]
        ordem = C.ordem_esforco(perguntas, ["deepseek", "gpt-oss"])
        ids = [q["id"] for q in perguntas]
        self.assertEqual([(ap, e, q["id"]) for ap, e, q in ordem],
                         [(ap, e, ids[i]) for ap in ("deepseek", "gpt-oss") for i, par in enumerate(
                             (("low", "medium"), ("medium", "low"), ("low", "medium"), ("medium", "low"))) for e in par])
        rel = Relogio()
        envios = {ap: Envio(certo_esforco(perguntas), relogio=rel) for ap in M.APELIDOS}
        rc, r = self.rodada_esforco(envios, perguntas, relogio=rel)
        self.assertEqual(rc, 0, r.parada)
        modelos = []
        for l in r.linhas:
            if l["modelo"] not in modelos:
                modelos.append(l["modelo"])
        self.assertEqual(modelos, ["deepseek", "luna", "haiku", "gemini", "gpt-oss"])
        for ap in M.APELIDOS:
            seq = [(l["id"], l["esforco"]) for l in r.linhas if l["modelo"] == ap]
            self.assertEqual(seq, [(q["id"], e) for _, e, q in C.ordem_esforco(perguntas, [ap])], ap)
        ini = envios["gpt-oss"].inicios
        self.assertEqual(len(ini), 8)
        self.assertTrue(all(b - a >= 60 for a, b in zip(ini, ini[1:])), ini)
        self.assertLess(min(b - a for a, b in zip(envios["luna"].inicios, envios["luna"].inicios[1:])), 60)

    def test_RC10_continuar_pula_o_feito_e_recusa_outra_pasta(self):
        """T-RC-10: `--continuar` skips each model, effort and question already answered; a folder with another effort, limit, number of attempts or question hash is refused with code 2 and 0 sends"""
        perguntas = self.perguntas["perguntas"][:2]
        envios = {ap: Envio(certo_esforco(perguntas)) for ap in M.APELIDOS}
        rc, r = self.rodada_esforco(envios, perguntas)
        res = self.saida / "resultados.jsonl"
        linhas = res.read_text().splitlines()
        res.write_text("\n".join(l for l in linhas if not ('"luna"' in l and '"medium"' in l)) + "\n")
        feitos = C.feitos(res, esforco=True)
        self.assertIn(("deepseek", "low", perguntas[0]["id"]), feitos)
        self.assertNotIn(("luna", "medium", perguntas[0]["id"]), feitos)
        envios = {ap: Envio(certo_esforco(perguntas)) for ap in M.APELIDOS}
        rc, r = self.rodada_esforco(envios, perguntas, feitos=feitos)
        self.assertEqual(rc, 0, r.parada)
        self.assertEqual({ap: len(e.chamadas) for ap, e in envios.items() if e.chamadas}, {"luna": 2})
        self.assertEqual({esforco_do(json.loads(c)) for c in envios["luna"].chamadas}, {"medium"})
        self.assertEqual(C.feitos(res), {(ap, q["id"]) for ap in M.APELIDOS for q in perguntas})  # the old key still reads
        # main: a folder from another effort, limit, attempts or question set; and a folder of the old round
        envio = Envio(certo_esforco(self.perguntas["fumaca"]))
        base = ("--comparar-esforco", "--rodada", "fumaca", "--precos", str(self.precos), "--livro", str(self.livro), "--saida", str(self.saida))
        info = {"rodada": "fumaca", "perguntas_sha256": self.perguntas["sha256"], "prefixo_sha256": hashlib.sha256(M.PREFIXO.encode()).hexdigest(),
                "modelos": {ap: M.MODELOS[ap][0] for ap in C.ordem_modelos(self.guarda())}, "livro_inicio": 0.0,
                "esforcos": ["low", "medium"], "limite_saida": 4000, "tentativas": 1}
        res.write_text(json.dumps({"modelo": "deepseek", "esforco": "low", "id": "f01", "concluida": True}) + "\n")
        for troca in ({"esforcos": ["low", "high"]}, {"limite_saida": 2000}, {"tentativas": 3}, {"perguntas_sha256": "0" * 64},
                      {"esforcos": None, "limite_saida": None, "tentativas": None}):
            with self.subTest(troca=troca):
                d = {**info, **troca}
                (self.saida / "rodada.json").write_text(json.dumps({k: v for k, v in d.items() if v is not None}), encoding="utf-8")
                with mock.patch.object(M, "enviador", lambda: envio):
                    rc, out, err = self._main(*base, "--continuar")
                self.assertEqual(rc, 2, err)
                self.assertIn("mudaram", err)
                self.assertEqual(len(envio.chamadas), 0)
        # and the old round refuses a folder of the effort round
        (self.saida / "rodada.json").write_text(json.dumps(info), encoding="utf-8")
        rc, out, err = self._main(*base[1:], "--continuar")
        self.assertEqual(rc, 2, err)
        self.assertIn("mudaram", err)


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

    def test_RC11_teto_antes_do_primeiro_envio(self):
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

    def test_RC12_reenvio_so_se_couber(self):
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

    def test_RC13_envio_acima_do_pior_caso_para_antes_do_seguinte(self):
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
    def test_RC14_ensaio_com_200_envios_falsos(self):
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

    def test_RC15_tres_tabelas_com_as_contas_da_pagina(self):
        """T-RC-15: `comparacao.md` has 3 tables: 10 rows per model and effort, 5 rows medium against low over complete pairs, and haiku against luna in each effort over the questions both answered completely"""
        md = self.md(self.cenario())
        cab, t1 = self.tabela(md, "| modelo | esforço |")
        for campo in ("acertos", "cortadas", "vazias", "sem resposta", "entrada", "saída cobrada", "raciocínio",
                      "porcentagem de raciocínio", "bytes visíveis", "US$", "tempo mediano do envio"):
            self.assertIn(campo, cab)
        self.assertEqual(len(t1), 10)
        col = [c.strip() for c in cab.strip("|").split("|")]
        row = {(r[0], r[1]): dict(zip(col, r)) for r in t1}
        h = row[("haiku", "medium")]
        self.assertEqual((h["acertos"], h["cortadas"], h["vazias"], h["sem resposta"]), ("18 de 20", "1", "1", "0"))
        self.assertEqual(h["saída cobrada"], str(19 * 100 + 4000))
        self.assertEqual(h["raciocínio"], "0 (20 informado, 0 calculado)")
        self.assertEqual(h["porcentagem de raciocínio"], "0,0%")
        self.assertEqual(row[("gpt-oss", "medium")]["sem resposta"], "1")
        self.assertEqual(row[("deepseek", "medium")]["raciocínio"], "não informado")
        self.assertEqual(row[("deepseek", "medium")]["porcentagem de raciocínio"], "não informado")
        self.assertEqual(row[("gemini", "medium")]["raciocínio"], "1200 (0 informado, 20 calculado)")
        self.assertEqual(row[("gemini", "medium")]["porcentagem de raciocínio"], "60,0%")
        self.assertEqual(row[("luna", "medium")]["US$"], f"{14 * 0.002 + 6 * 0.0008:.6f}")
        self.assertEqual(row[("deepseek", "medium")]["tempo mediano do envio"], "2.0 s")
        cab2, t2 = self.tabela(md, "| modelo | pares completos |")
        self.assertEqual([r[0] for r in t2], ["deepseek", "luna", "haiku", "gemini", "gpt-oss"])
        col2 = [c.strip() for c in cab2.strip("|").split("|")]
        d = {r[0]: dict(zip(col2, r)) for r in t2}
        self.assertEqual(d["haiku"]["pares completos"], "19 de 20")  # the cut answer leaves the pair; the empty stays
        self.assertEqual(d["gpt-oss"]["pares completos"], "19 de 20")
        self.assertEqual(d["deepseek"]["saída: vezes"], "2,38")  # (15 x 300 + 5 x 50) / 2000
        self.assertEqual(d["deepseek"]["saída: menor e maior"], "0,50 a 3,00")
        self.assertEqual(d["deepseek"]["saída: médio maior em"], "15 de 20")
        self.assertEqual(d["deepseek"]["tempo: vezes"], "2,00")
        self.assertEqual(d["gemini"]["acertos: ganhas e perdidas"], "0 e 2")
        self.assertEqual(d["haiku"]["acertos: ganhas e perdidas"], "0 e 2")
        self.assertEqual(d["haiku"]["sem g10 e l07"], "0 e 2")
        cab3, t3 = self.tabela(md, "| esforço | modelo | perguntas |")
        for campo in ("saída cobrada", "raciocínio", "tokens visíveis", "bytes visíveis"):
            self.assertIn(campo, cab3)
        col3 = [c.strip() for c in cab3.strip("|").split("|")]
        h = {(r[0], r[1]): dict(zip(col3, r)) for r in t3}
        self.assertEqual(sorted(h), [("low", "haiku"), ("low", "luna"), ("medium", "haiku"), ("medium", "luna")])
        self.assertEqual(h[("medium", "haiku")]["perguntas"], "19")
        self.assertEqual(h[("medium", "luna")]["saída cobrada"], str(14 * 200 + 6 * 80 - 200))  # g03 is out (haiku cut)
        self.assertEqual(h[("medium", "haiku")]["tokens visíveis"], str(19 * 100))
        self.assertEqual(h[("low", "luna")]["tokens visíveis"], str(20 * 60))
        # a missing count is "não informado", never 0
        sem = [l if l["modelo"] != "luna" else {**l, "raciocinio": None, "origem_raciocinio": None} for l in self.cenario()]
        _, t3 = self.tabela(self.md(sem), "| esforço | modelo | perguntas |")
        self.assertIn("não informado", {(r[0], r[1]): r for r in t3}[("low", "luna")])

    def test_RC16_teste_exato_e_frases_fixas(self):
        """T-RC-16: per model and measure, below 0.05 "neste teste, o médio gastou (demorou, acertou) mais" or "menos" with the value, else "não separa"; 15 to 5 gives 0.041 and 14 to 6 gives 0.115; the 4 fixed warnings and the method limits"""
        for a, b, p in ((15, 5, 0.041), (14, 6, 0.115), (6, 0, 0.031), (5, 0, 0.063), (0, 0, 1.0), (5, 15, 0.041)):
            self.assertAlmostEqual(C.teste_sinal(a, b), p, delta=0.0005 + 1e-9)  # the plan's values in 3 places (5 to 0 is 0.0625)
        md = self.md(self.cenario())
        linha_de = lambda ap: next(l for l in md.splitlines() if l.startswith(f"- {ap}:"))
        ds = linha_de("deepseek")
        self.assertIn("saída cobrada: neste teste, o médio gastou mais (p = 0,041)", ds)
        self.assertIn("US$: neste teste, o médio gastou mais (p = 0,041)", ds)
        self.assertIn("tempo: neste teste, o médio demorou mais (p = 0,000)", ds)
        self.assertNotIn("não dá para saber", ds)
        lu = linha_de("luna")
        self.assertIn("saída cobrada: não separa (p = 0,115)", lu)
        self.assertIn("não dá para saber se o médio foi respeitado", lu)
        self.assertIn("acertos: não separa", linha_de("haiku"))
        self.assertIn("não dá para saber se o médio foi respeitado", linha_de("haiku"))
        # accuracy that separates: 6 to 0
        L = [l for l in self.cenario() if l["modelo"] == "luna"]
        L = [{**l, "estado": "errada"} if l["esforco"] == "low" and l["id"] in self.ids[:6] else l for l in L]
        self.assertIn("acertos: neste teste, o médio acertou mais (p = 0,031)", next(
            l for l in self.md(L).splitlines() if l.startswith("- luna:")))
        for aviso in ("`g10` e `l07` têm gabarito discutível", "o mesmo nome de esforço não é o mesmo esforço entre provedores",
                      "no deepseek, médio é igual a alto (F-06)", "cada modelo conta tokens do seu jeito, por isso os bytes",
                      "1 execução, sem fixar o sorteio do modelo", "variação de um dia para o outro não foi medida",
                      "1 pode passar por acaso", "tirar as cortadas pode deixar a razão do médio menor que a real",
                      "o tempo inclui a rede deste servidor", "custo do livro, não é a conta do provedor",
                      "sha256 das perguntas: " + self.perguntas["sha256"], "esforço: low e medium", "limite de 4000 tokens"):
            self.assertIn(aviso.lower(), md.lower(), aviso)
        self.assertFalse(md.startswith("ENSAIO"))
        md_e = C.comparacao_esforco(self.cenario(), self.p20, ensaio=True, hoje=HOJE)
        self.assertEqual(md_e.splitlines()[0], "ENSAIO: nenhum modelo real")


class TestReadmeEsforco(unittest.TestCase):
    def test_RC17_readme_cita_o_ensaio_com_comparar_esforco(self):
        """T-RC-17: the README cites the rehearsal command with `--comparar-esforco` in up to 5 lines, with 0 numbers from a paid round"""
        rd = (RAIZ / "README.md").read_text(encoding="utf-8").splitlines()
        com = [i for i, l in enumerate(rd) if "--comparar-esforco" in l]
        self.assertTrue(com)
        self.assertTrue(any("comparar-modelos --ensaio --comparar-esforco" in rd[i] for i in com))
        bloco = rd[min(com):max(com) + 1]
        self.assertLessEqual(len(bloco), 5)
        texto = "\n".join(bloco)
        self.assertNotIn("US$", texto)
        self.assertNotRegex(texto, r"\d+[.,]\d+")


if __name__ == "__main__":
    unittest.main()
