"""Reasoning, the review's fix pass: a huge count, a question already paid for, the reasoning cell and the phrase with no
pair; fake senders and fictitious prices only (no paid call, no network)."""
import json, unittest
import comparar_modelos, gasto, modelos_agente
from tests import test_rc_s2 as S2
from tests.test_rc_s2 import BaseEsforco, certo_esforco
from tests.test_sb_s4 import Envio

M, C = modelos_agente, comparar_modelos


class TestCorrecao(BaseEsforco):
    def caso_RC18_contagem_gigante_para_com_codigo_4(self):
        """T-RC-18 (S1-1): a count too large for a float stops with the spending error, the send counted at its reserved worst case, never a crash"""
        perguntas = self.perguntas["fumaca"]
        ok = certo_esforco(perguntas)
        for campo in ("completion_tokens", "total_tokens"):
            with self.subTest(campo=campo):
                self.livro.unlink(missing_ok=True)

                def gigante(n, corpo):
                    st, r = ok(n, corpo)
                    r["usage"][campo] = 10 ** 400
                    return st, r
                g = self.guarda()
                orc = M.Orcamento(g.livro, M.TETO_USD, pendente=M.pior_envio(g, "gemini", 4000))
                m = M.ModeloReal("gemini", g, orc, lambda: "falsa", Envio(gigante), esperar=lambda s: None, esforco="medium", limite=4000)
                with self.assertRaises(gasto.GastoError):
                    m.pedir(perguntas[0]["pergunta"])
                self.assertGreater(m.usd, 0)
                self.assertLessEqual(m.usd, M.pior_envio(g, "gemini", 4000) + 1e-12)
                self.assertGreaterEqual(gasto.Livro(self.livro).gasto(), m.usd - 1e-12)
        # in the round: exit 4, not a traceback
        perguntas = self.perguntas["perguntas"][:1]
        envios = {ap: Envio(certo_esforco(perguntas)) for ap in M.APELIDOS}

        def gig(n, corpo):
            st, r = certo_esforco(perguntas)(n, corpo)
            r["usage"]["completion_tokens"] = 10 ** 400
            return st, r
        envios["luna"] = Envio(gig)
        self.livro.unlink(missing_ok=True)
        rc, r = self.rodada_esforco(envios, perguntas)
        self.assertEqual(rc, 4)
        self.assertEqual(len(envios["haiku"].chamadas), 0)

    def caso_RC19_continuar_nao_reenvia_pergunta_paga(self):
        """T-RC-19 (S2-2): a round stopped by the spending error in the middle of a question writes its line, and `--continuar` does not send that question again"""
        perguntas = self.perguntas["perguntas"][:2]
        envios = {ap: Envio(certo_esforco(perguntas)) for ap in M.APELIDOS}

        def estimador(n, corpo):  # the 2nd gemini send counts far above the reservation: the ledger closes it and stops
            st, r = certo_esforco(perguntas)(n, corpo)
            if n == 2:
                r["usage"] = {"prompt_tokens": 3000, "completion_tokens": 100, "total_tokens": 40000}
            return st, r
        envios["gemini"] = Envio(estimador)
        rc, r = self.rodada_esforco(envios, perguntas)
        self.assertEqual(rc, 4)
        self.assertIn("estimador", r.parada)
        self.assertEqual(len(envios["gemini"].chamadas), 2)
        ult = r.linhas[-1]
        self.assertEqual((ult["modelo"], ult["esforco"], ult["id"]), ("gemini", "medium", perguntas[0]["id"]))
        self.assertEqual((ult["concluida"], ult["estado"], ult["envios"]), (False, "parado", 1))
        self.assertGreater(ult["usd"], 0)
        res = self.saida / "resultados.jsonl"
        feitos = C.feitos(res, esforco=True)
        self.assertIn(("gemini", "medium", perguntas[0]["id"]), feitos)
        envios = {ap: Envio(certo_esforco(perguntas)) for ap in M.APELIDOS}
        rc, r = self.rodada_esforco(envios, perguntas, feitos=feitos)
        self.assertEqual(rc, 0, r.parada)
        self.assertEqual(len(envios["gemini"].chamadas), 2)  # only the 2nd question, in its 2 efforts
        self.assertEqual({ap for ap, e in envios.items() if e.chamadas}, {"gemini", "gpt-oss"})
        # the table counts it as without answer, never as an answer
        todas = [json.loads(t) for t in res.read_text().splitlines() if t.strip()]
        md = C.comparacao_esforco(todas, perguntas, hoje="2026-12-26")
        _, t1 = S2.TestTabelaEsforco.tabela(None, md, "| modelo | esforço |")
        g = next(x for x in t1 if x[:2] == ["gemini", "medium"])
        self.assertEqual(g[2:6], ["1 de 2", "0", "0", "1"])  # paid, not answered: without answer, and not sent again


if __name__ == "__main__":
    unittest.main()
